#!/usr/bin/env python3
"""Collect a daily, privacy-minimised OpenStreetMap fire-hydrant snapshot."""
from __future__ import annotations

import json
import time
from urllib.parse import urlencode
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
CONFIG = json.loads((ROOT / "config.json").read_text())
DATA = ROOT / "site" / "data"
SNAPSHOT = DATA / "snapshot.json"
HISTORY = DATA / "history.json"
ERROR_BODY_LIMIT = 1200
FIELDS = {
    "type": ["fire_hydrant:type", "fire_hydrant"],
    "position": ["fire_hydrant:position"],
    "water_source": ["water_source", "fire_hydrant:water_source"],
    "pressure": ["fire_hydrant:pressure"],
    "diameter": ["fire_hydrant:diameter"],
    "flow_capacity": ["fire_hydrant:flow_capacity"],
    "ref": ["ref"],
    "manufacturer": ["manufacturer"],
    "access": ["access"],
}
TAG_KEYS = set(sum(FIELDS.values(), [])) | {"emergency", "amenity", "disused:emergency"}


class EndpointUnavailable(RuntimeError):
    """An Overpass endpoint could not complete a query."""


def query_tiles():
    """Return an overlapping grid covering the configured UK bounding box."""
    bounds = CONFIG["query_bounds"]
    south, west = float(bounds["south"]), float(bounds["west"])
    north, east = float(bounds["north"]), float(bounds["east"])
    grid = int(CONFIG.get("query_grid_size", 2))
    overlap = float(CONFIG.get("query_overlap_degrees", 0.02))

    if not (-90 <= south < north <= 90 and -180 <= west < east <= 180):
        raise ValueError("Invalid query_bounds: expected south < north and west < east.")
    if grid < 1 or overlap < 0:
        raise ValueError("query_grid_size must be positive and query_overlap_degrees cannot be negative.")

    lat_step = (north - south) / grid
    lon_step = (east - west) / grid
    tiles = []
    for row in range(grid):
        tile_south = south + row * lat_step
        tile_north = south + (row + 1) * lat_step
        if row > 0:
            tile_south -= overlap
        if row < grid - 1:
            tile_north += overlap

        for column in range(grid):
            tile_west = west + column * lon_step
            tile_east = west + (column + 1) * lon_step
            if column > 0:
                tile_west -= overlap
            if column < grid - 1:
                tile_east += overlap
            tiles.append((tile_south, tile_west, tile_north, tile_east))
    return tiles


def query_text(bbox=None):
    """Build one UK-bounded query for a full area or a smaller bounding box."""
    area = CONFIG["overpass_area_filter"]
    timeout = int(CONFIG.get("overpass_timeout_seconds", 180))
    if bbox is None:
        bounds = CONFIG["query_bounds"]
        bbox = (
            bounds["south"], bounds["west"], bounds["north"], bounds["east"]
        )
    south, west, north, east = (float(value) for value in bbox)
    bbox_filter = f"({south:.6f},{west:.6f},{north:.6f},{east:.6f})"

    return f"""[out:json][timeout:{timeout}];
{area}->.searchArea;
(
  nwr(area.searchArea){bbox_filter}["emergency"="fire_hydrant"];
  nwr(area.searchArea){bbox_filter}["amenity"="fire_hydrant"];
  nwr(area.searchArea){bbox_filter}["disused:emergency"="fire_hydrant"];
);
out center;"""


def _response_error_body(response):
    return response.decode("utf-8", errors="replace")[:ERROR_BODY_LIMIT] or "<empty response body>"


def _request_overpass(endpoint, bbox):
    """Make one bounded POST and validate the JSON response."""
    body = urlencode({"data": query_text(bbox)}).encode("ascii")
    timeout = int(CONFIG.get("overpass_timeout_seconds", 180)) + 30
    request = Request(
        endpoint,
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "User-Agent": "FireHydrantEditathonDashboard/1.0 (https://github.com/Moohan/fire-hydrant-editathon)",
        },
    )

    try:
        with urlopen(request, timeout=timeout) as response:
            response_body = response.read()
    except HTTPError as exc:
        detail = _response_error_body(exc.read())
        message = f"HTTP {exc.code}: {detail}"
        if exc.code == 400:
            raise RuntimeError(f"Overpass rejected the query at {endpoint}: {message}") from exc
        raise EndpointUnavailable(f"{endpoint}: {message}") from exc
    except (URLError, TimeoutError) as exc:
        raise EndpointUnavailable(f"{endpoint}: {exc}") from exc

    try:
        payload = json.loads(response_body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        detail = _response_error_body(response_body)
        if "parse error" in detail.lower() or "syntax error" in detail.lower():
            raise RuntimeError(f"Overpass rejected the query at {endpoint}: {detail}") from exc
        raise EndpointUnavailable(
            f"{endpoint}: response was not valid JSON ({exc}); body: {detail}"
        ) from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        detail = payload.get("remark", "JSON response did not contain an 'elements' array") if isinstance(payload, dict) else "JSON response was not an object"
        raise EndpointUnavailable(f"{endpoint}: {detail}")
    if payload.get("remark"):
        raise EndpointUnavailable(f"{endpoint}: {payload['remark']}")
    return payload


def fetch():
    """Fetch every tile from one provider, switching provider on any endpoint failure.

    Partial results are discarded when a provider fails. This prevents a snapshot
    from silently mixing different providers or data timestamps.
    """
    endpoints = CONFIG.get("overpass_endpoints", [])
    if not endpoints:
        raise RuntimeError("No Overpass endpoints are configured.")

    tiles = query_tiles()
    errors = []
    pause = float(CONFIG.get("query_pause_seconds", 1))

    for endpoint in endpoints:
        elements_by_id = {}
        timestamps = []
        try:
            for index, bbox in enumerate(tiles, start=1):
                payload = _request_overpass(endpoint, bbox)
                for element in payload["elements"]:
                    key = (element.get("type"), element.get("id"))
                    if None not in key:
                        elements_by_id.setdefault(key, element)
                timestamp = payload.get("osm3s", {}).get("timestamp_osm_base")
                if timestamp:
                    timestamps.append(timestamp)
                print(
                    f"Fetched tile {index}/{len(tiles)} from {endpoint}: "
                    f"{len(payload['elements'])} returned objects.",
                    flush=True,
                )
                if index < len(tiles) and pause:
                    time.sleep(pause)
        except EndpointUnavailable as exc:
            errors.append(str(exc))
            print(f"Skipping unavailable Overpass endpoint: {exc}", flush=True)
            continue

        oldest_timestamp = min(timestamps) if timestamps else None
        return {
            "elements": list(elements_by_id.values()),
            "osm3s": {"timestamp_osm_base": oldest_timestamp},
        }

    raise RuntimeError(
        f"All Overpass endpoints failed to complete {len(tiles)} bounded queries: "
        + "; ".join(errors)
    )


def normalise(item):
    tags = {k: v for k, v in (item.get("tags") or {}).items() if k in TAG_KEYS}
    if item.get("lat") is not None:
        lat, lon = item["lat"], item["lon"]
    elif item.get("center"):
        lat, lon = item["center"]["lat"], item["center"]["lon"]
    else:
        lat = lon = None
    if tags.get("emergency") == "fire_hydrant":
        status = "active"
    elif tags.get("disused:emergency") == "fire_hydrant":
        status = "disused"
    elif tags.get("amenity") == "fire_hydrant":
        status = "legacy"
    else:
        return None
    return {"type": item["type"], "id": item["id"], "lat": lat, "lon": lon, "status": status, "tags": tags}


def summarise(elements):
    active = [e for e in elements if e["status"] == "active"]
    types = Counter(next((e["tags"][k] for k in FIELDS["type"] if e["tags"].get(k)), "unspecified") for e in active)
    coverage = []
    for field, keys in FIELDS.items():
        count = sum(any(e["tags"].get(k) for k in keys) for e in active)
        coverage.append({"field": field, "label": field.replace("_", " ").title(), "count": count, "percentage": round(count * 100 / len(active), 1) if active else 0})
    return {"active_count": len(active), "legacy_count": sum(e["status"] == "legacy" for e in elements), "disused_count": sum(e["status"] == "disused" for e in elements), "breakdowns": {"type": dict(types)}, "coverage": coverage}


def main():
    DATA.mkdir(parents=True, exist_ok=True)
    raw = fetch()
    elements = [e for item in raw.get("elements", []) if (e := normalise(item))]
    minimum = int(CONFIG.get("minimum_expected_elements", 1))
    if len(elements) < minimum:
        raise RuntimeError(f"Received only {len(elements)} objects; below safety threshold {minimum}. Existing snapshot retained.")
    elements.sort(key=lambda e: (e["type"], e["id"]))
    summary = summarise(elements)
    now = datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    previous = json.loads(SNAPSHOT.read_text()) if SNAPSHOT.exists() else {}
    history = json.loads(HISTORY.read_text()) if HISTORY.exists() else {"schema_version": 1, "records": []}
    old_ids = {f'{e["type"]}/{e["id"]}' for e in previous.get("elements", []) if e.get("status") == "active"}
    new_ids = {f'{e["type"]}/{e["id"]}' for e in elements if e["status"] == "active"}
    baseline = not bool(previous.get("generated_at"))
    record = {"date": now[:10], "active_count": summary["active_count"], "legacy_count": summary["legacy_count"], "disused_count": summary["disused_count"], "added_to_active_set": None if baseline else len(new_ids - old_ids), "removed_from_active_set": None if baseline else len(old_ids - new_ids), "is_baseline": baseline}
    records = history.get("records", [])
    if records and records[-1].get("date") == record["date"]:
        records[-1] = record
    else:
        records.append(record)
    snapshot = {"schema_version": 1, "status": "ready", "region": {"name": CONFIG["region_name"], "iso": CONFIG["region_iso"]}, "generated_at": now, "osm_data_timestamp": raw.get("osm3s", {}).get("timestamp_osm_base"), "summary": summary, "elements": elements}
    SNAPSHOT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n")
    HISTORY.write_text(json.dumps({"schema_version": 1, "baseline_date": records[0]["date"] if records else now[:10], "baseline_active_count": next((r["active_count"] for r in records if r.get("is_baseline")), None), "records": records}, ensure_ascii=False, indent=2) + "\n")
    print(f"Saved {len(elements)} objects; {summary['active_count']} active hydrants.")


if __name__ == "__main__":
    main()
