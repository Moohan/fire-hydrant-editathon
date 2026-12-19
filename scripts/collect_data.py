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
RETRYABLE_HTTP_STATUS = {408, 425, 429, 500, 502, 503, 504}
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


def query_text():
    """Build a compact, UK-bounded query using supported Overpass QL syntax."""
    area = CONFIG["overpass_area_filter"]
    timeout = int(CONFIG.get("overpass_timeout_seconds", 180))
    return f"""[out:json][timeout:{timeout}];
{area}->.searchArea;
(
  nwr(area.searchArea)["emergency"="fire_hydrant"];
  nwr(area.searchArea)["amenity"="fire_hydrant"];
  nwr(area.searchArea)["disused:emergency"="fire_hydrant"];
);
out center;"""


def _response_error_body(response):
    return response.decode("utf-8", errors="replace")[:ERROR_BODY_LIMIT] or "<empty response body>"


def fetch():
    """Fetch data, failing over and retrying transient endpoint failures."""
    body = urlencode({"data": query_text()}).encode("ascii")
    timeout = int(CONFIG.get("overpass_timeout_seconds", 180)) + 30
    endpoints = CONFIG.get("overpass_endpoints", [])
    retry_delays = CONFIG.get("overpass_retry_delays_seconds", [15, 30])
    if not endpoints:
        raise RuntimeError("No Overpass endpoints are configured.")

    errors = []
    for attempt in range(len(retry_delays) + 1):
        retry_after = 0
        for endpoint in endpoints:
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
                try:
                    payload = json.loads(response_body.decode("utf-8"))
                except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                    raise ValueError(
                        f"HTTP response was not valid UTF-8 JSON ({exc}); "
                        f"body: {_response_error_body(response_body)}"
                    ) from exc
                if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
                    raise ValueError(
                        "HTTP response JSON did not contain an 'elements' array; "
                        f"body: {_response_error_body(response_body)}"
                    )
                return payload
            except HTTPError as exc:
                detail = _response_error_body(exc.read())
                message = f"{endpoint}: HTTP {exc.code}: {detail}"
                if exc.code not in RETRYABLE_HTTP_STATUS:
                    raise RuntimeError(f"Overpass rejected the query. {message}") from exc
                errors.append(message)
                try:
                    retry_after = max(retry_after, int((exc.headers or {}).get("Retry-After", 0)))
                except (TypeError, ValueError):
                    pass
            except (URLError, TimeoutError, ValueError) as exc:
                errors.append(f"{endpoint}: {exc}")

        if attempt < len(retry_delays):
            delay = max(int(retry_delays[attempt]), retry_after)
            print(
                f"All Overpass endpoints failed on attempt {attempt + 1}; "
                f"retrying in {delay} seconds.",
                flush=True,
            )
            time.sleep(delay)

    raise RuntimeError("All Overpass endpoints failed after retries: " + "; ".join(errors))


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
