#!/usr/bin/env python3
"""Collect one regional, privacy-minimised OpenStreetMap fire-hydrant snapshot."""
from __future__ import annotations

import argparse
import json
import math
import re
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
REGION_DATA = DATA / "regions"
OVERVIEW = DATA / "overview.json"
REFRESH_STATE = DATA / "refresh-state.json"
SUBREGION_DATA = DATA / "subregions"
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
TAG_KEYS = set(sum(FIELDS.values(), [])) | {
    "emergency", "amenity", "disused:emergency", "indication:emergency", "fire_hydrant:diameter:signed"
}
STANDARD_TYPES = {"underground", "pillar", "wall", "pipe"}
STANDARD_POSITIONS = {"green", "sidewalk", "lane", "parking_lot"}
UNCERTAIN_DIAMETER_MARKERS = ("prob", "unknown", "nn", "fixme", "?", ";")


class EndpointUnavailable(RuntimeError):
    """An Overpass endpoint could not complete a query."""


def now_utc():
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def region_paths(region):
    folder = REGION_DATA / region["slug"]
    return folder / "snapshot.json", folder / "history.json"


def subregion_paths(subregion):
    folder = SUBREGION_DATA / subregion["slug"]
    return folder / "snapshot.json", folder / "history.json"


def scope_paths(area, scope):
    return subregion_paths(area) if scope == "subregion" else region_paths(area)


def scope_state_key(area, scope):
    return f"subregion:{area['slug']}" if scope == "subregion" else area["slug"]


def query_text(region):
    """Query a single ITL1 region using its OpenStreetMap boundary area."""
    timeout = int(CONFIG.get("overpass_timeout_seconds", 120))
    area_id = int(region["area_id"])
    return f"""[out:json][timeout:{timeout}];
area({area_id})->.region;
.region out;
(
  nwr(area.region)["emergency"="fire_hydrant"];
  nwr(area.region)["amenity"="fire_hydrant"];
  nwr(area.region)["disused:emergency"="fire_hydrant"];
  nwr(area.region)["emergency"="fire_hydrant_sign"];
  nwr(area.region)["indication:emergency"="fire_hydrant"];
);
out center;"""


def _response_error_body(response):
    return response.decode("utf-8", errors="replace")[:ERROR_BODY_LIMIT] or "<empty response body>"


def _request_overpass(endpoint, region):
    body = urlencode({"data": query_text(region)}).encode("ascii")
    timeout = int(CONFIG.get("overpass_timeout_seconds", 120)) + 30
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
        raise EndpointUnavailable(f"{endpoint}: response was not valid JSON ({exc}); body: {detail}") from exc

    if not isinstance(payload, dict) or not isinstance(payload.get("elements"), list):
        detail = payload.get("remark", "JSON response did not contain an 'elements' array") if isinstance(payload, dict) else "JSON response was not an object"
        raise EndpointUnavailable(f"{endpoint}: {detail}")
    if payload.get("remark"):
        raise EndpointUnavailable(f"{endpoint}: {payload['remark']}")
    if not any(item.get("type") == "area" and item.get("id") == int(region["area_id"]) for item in payload["elements"]):
        raise EndpointUnavailable(f"{endpoint}: configured regional boundary area {region['area_id']} was not returned")
    if not payload.get("osm3s", {}).get("timestamp_osm_base"):
        raise EndpointUnavailable(f"{endpoint}: response did not include an OSM data timestamp")
    return payload


def fetch(region):
    """Fetch one region from one provider, falling back only after a failed request."""
    endpoints = CONFIG.get("overpass_endpoints", [])
    if not endpoints:
        raise RuntimeError("No Overpass endpoints are configured.")
    errors = []
    for endpoint in endpoints:
        try:
            payload = _request_overpass(endpoint, region)
            print(f"Fetched {len(payload['elements'])} objects for {region['name']} from {endpoint}.", flush=True)
            return payload
        except EndpointUnavailable as exc:
            errors.append(str(exc))
            print(f"Skipping unavailable Overpass endpoint: {exc}", flush=True)
    raise RuntimeError(f"All Overpass endpoints failed for {region['name']}: " + "; ".join(errors))


def _normalised_coordinates(item):
    if item.get("lat") is not None:
        return item["lat"], item["lon"]
    if item.get("center"):
        return item["center"]["lat"], item["center"]["lon"]
    return None, None


def normalise(item):
    tags = {k: v for k, v in (item.get("tags") or {}).items() if k in TAG_KEYS}
    lat, lon = _normalised_coordinates(item)
    if tags.get("emergency") == "fire_hydrant":
        status = "active"
    elif tags.get("disused:emergency") == "fire_hydrant":
        status = "disused"
    elif tags.get("amenity") == "fire_hydrant":
        status = "legacy"
    else:
        return None
    return {"type": item["type"], "id": item["id"], "lat": lat, "lon": lon, "status": status, "tags": tags}


def normalise_sign(item):
    tags = {k: v for k, v in (item.get("tags") or {}).items() if k in TAG_KEYS}
    if tags.get("emergency") != "fire_hydrant_sign" and tags.get("indication:emergency") != "fire_hydrant":
        return None
    lat, lon = _normalised_coordinates(item)
    return {"type": item["type"], "id": item["id"], "lat": lat, "lon": lon, "tags": tags}


def diameter_millimetres(value):
    """Interpret an OSM hydrant diameter without guessing an absent unit.

    Bare numeric values default to millimetres. Inch values need an explicit
    inch marker, such as 4" or 4 in. Return None for ambiguous free text.
    """
    text = str(value or "").strip().lower().replace(",", ".")
    match = re.fullmatch(
        r"""(\d+(?:\.\d+)?)\s*(mm|millimetres?|millimeters?|in|inch(?:es)?|"|″|'')?""",
        text,
        flags=re.IGNORECASE,
    )
    if not match:
        return None
    amount = float(match.group(1))
    unit = (match.group(2) or "mm").strip()
    if unit in {'"', "″", "''", "in", "inch", "inches"}:
        return round(amount * 25.4, 1)
    return amount


def possible_legacy_inch_value(value):
    """Flag small unqualified numbers for review, without assuming inches."""
    text = str(value or "").strip().replace(",", ".")
    if not re.fullmatch(r"\d+(?:\.\d+)?", text):
        return False
    amount = float(text)
    return 1 <= amount <= 12


def has_valid_coordinates(element):
    lat, lon = element.get("lat"), element.get("lon")
    return (
        isinstance(lat, (int, float)) and not isinstance(lat, bool)
        and isinstance(lon, (int, float)) and not isinstance(lon, bool)
        and -90 <= lat <= 90 and -180 <= lon <= 180
    )


def quality_flags(element):
    """Return firefighter-relevant review prompts, not definitive errors."""
    if element.get("status") != "active":
        return []
    tags = element.get("tags") or {}
    hydrant_type = tags.get("fire_hydrant:type") or tags.get("fire_hydrant")
    position = tags.get("fire_hydrant:position")
    diameter = str(tags.get("fire_hydrant:diameter") or "").strip()
    diameter_signed = tags.get("fire_hydrant:diameter:signed")
    flags = []
    if not has_valid_coordinates(element):
        flags.append("missing_coordinates")
    if not hydrant_type:
        flags.append("missing_type")
    elif hydrant_type not in STANDARD_TYPES:
        flags.append("nonstandard_type")
    if not position:
        flags.append("missing_position")
    elif position not in STANDARD_POSITIONS:
        flags.append("nonstandard_position")
    if diameter_signed == "no":
        flags.append("diameter_unreadable")
    elif not diameter:
        flags.append("missing_diameter")
    elif diameter_millimetres(diameter) is None:
        flags.append("ambiguous_diameter")
    elif possible_legacy_inch_value(diameter):
        flags.append("possible_inch_value")
    return flags


def quality_summary(elements):
    active = [e for e in elements if e.get("status") == "active"]
    counts = Counter(flag for element in active for flag in quality_flags(element))
    coordinates = Counter(
        (element.get("lat"), element.get("lon"))
        for element in active
        if has_valid_coordinates(element)
    )
    duplicate_groups = [point for point, count in coordinates.items() if count > 1]
    return {
        "missing_coordinates_count": counts["missing_coordinates"],
        "missing_type_count": counts["missing_type"],
        "missing_position_count": counts["missing_position"],
        "missing_diameter_count": counts["missing_diameter"],
        "diameter_unreadable_count": counts["diameter_unreadable"],
        "nonstandard_type_count": counts["nonstandard_type"],
        "nonstandard_position_count": counts["nonstandard_position"],
        "ambiguous_diameter_count": counts["ambiguous_diameter"],
        "possible_inch_value_count": counts["possible_inch_value"],
        "co_located_group_count": len(duplicate_groups),
        "co_located_object_count": sum(coordinates[point] for point in duplicate_groups),
    }


def summarise(elements):
    active = [e for e in elements if e["status"] == "active"]
    types = Counter(next((e["tags"][k] for k in FIELDS["type"] if e["tags"].get(k)), "unspecified") for e in active)
    coverage = []
    for field, keys in FIELDS.items():
        count = sum(any(e["tags"].get(k) for k in keys) for e in active)
        coverage.append({"field": field, "label": field.replace("_", " ").title(), "count": count, "percentage": round(count * 100 / len(active), 1) if active else 0})
    return {
        "active_count": len(active),
        "legacy_count": sum(e["status"] == "legacy" for e in elements),
        "disused_count": sum(e["status"] == "disused" for e in elements),
        "breakdowns": {"type": dict(types)},
        "coverage": coverage,
        "quality": quality_summary(elements),
    }


def read_json(path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def choose_region():
    """Choose the least recently attempted region; missing attempts come first."""
    state = read_json(REFRESH_STATE, {"last_attempted_at": {}})
    attempts = state.get("last_attempted_at", {})
    regions = CONFIG["regions"]
    return min(regions, key=lambda r: (attempts.get(r["slug"], ""), regions.index(r)))


def update_history(history, record, baseline):
    """Preserve the first successful baseline, including on repeat same-day refreshes."""
    records = list(history.get("records", []))
    baseline_count = history.get("baseline_active_count")
    baseline_date = history.get("baseline_date")

    # Repair histories written by the earlier same-day replacement behaviour.
    if records and baseline_count is None:
        baseline_record = next((item for item in records if item.get("is_baseline")), None)
        if baseline_record is None:
            baseline_record = records[0]
            baseline_record = {
                **baseline_record,
                "is_baseline": True,
                "added_to_active_set": None,
                "removed_from_active_set": None,
            }
            records[0] = baseline_record
        baseline_count = baseline_record.get("active_count")
        baseline_date = baseline_record.get("date")

    if not records:
        record = {**record, "is_baseline": True, "added_to_active_set": None, "removed_from_active_set": None}
        records.append(record)
        baseline_count = record["active_count"]
        baseline_date = record["date"]
    elif records and records[-1].get("date") == record.get("date"):
        # A same-day refresh must not overwrite the baseline record.
        if not records[-1].get("is_baseline"):
            records[-1] = record
    else:
        records.append(record)

    if baseline_count is None and records:
        baseline_record = next((item for item in records if item.get("is_baseline")), records[0])
        baseline_count = baseline_record.get("active_count")
        baseline_date = baseline_record.get("date")

    return {
        "schema_version": 1,
        "baseline_date": baseline_date or (records[0]["date"] if records else record["date"]),
        "baseline_active_count": baseline_count,
        "records": records,
    }


def aggregate_history(regions):
    dates = sorted({record["date"] for region in regions for record in region.get("history", [])})
    output = []
    for date in dates:
        active = legacy = disused = 0
        included = 0
        for region in regions:
            prior = [record for record in region.get("history", []) if record["date"] <= date]
            if prior:
                latest = prior[-1]
                active += latest["active_count"]
                legacy += latest["legacy_count"]
                disused += latest["disused_count"]
                included += 1
        if included:
            output.append({"date": date, "active_count": active, "legacy_count": legacy, "disused_count": disused, "regions_included": included})
    return output


def build_overview():
    region_rows = []
    region_histories = []
    totals = {"active_count": 0, "legacy_count": 0, "disused_count": 0}
    type_counts = Counter()
    coverage_counts = Counter()
    quality_counts = Counter()
    refresh_state = read_json(REFRESH_STATE, {"last_attempted_at": {}, "status": {}, "last_error": {}})
    for region in CONFIG["regions"]:
        snapshot_path, history_path = region_paths(region)
        snapshot = read_json(snapshot_path, {})
        history = read_json(history_path, {"records": []})
        summary = snapshot.get("summary") or {}
        ready = bool(snapshot.get("generated_at"))
        for key in totals:
            totals[key] += int(summary.get(key, 0))
        type_counts.update(summary.get("breakdowns", {}).get("type", {}))
        for item in summary.get("coverage", []):
            coverage_counts[item["field"]] += int(item.get("count", 0))
        quality_counts.update(summary.get("quality", {}))
        region_rows.append({
            "slug": region["slug"],
            "name": region["name"],
            "code": region["code"],
            "status": "ready" if ready else "awaiting_first_refresh",
            "generated_at": snapshot.get("generated_at"),
            "last_attempted_at": refresh_state.get("last_attempted_at", {}).get(region["slug"]),
            "refresh_status": refresh_state.get("status", {}).get(region["slug"], "never_attempted"),
            "last_error": refresh_state.get("last_error", {}).get(region["slug"]),
            "baseline_date": history.get("baseline_date"),
            "baseline_active_count": history.get("baseline_active_count"),
            "history_points": len(history.get("records", [])),
            "change_since_baseline": (
                int(summary.get("active_count", 0)) - int(history["baseline_active_count"])
                if history.get("baseline_active_count") is not None and len(history.get("records", [])) > 1
                else None
            ),
            "summary": summary,
        })
        region_histories.append(history.get("records", []))

    subregion_rows = []
    for subregion in CONFIG.get("subregions", []):
        snapshot_path, history_path = subregion_paths(subregion)
        snapshot = read_json(snapshot_path, {})
        history = read_json(history_path, {"records": []})
        key = scope_state_key(subregion, "subregion")
        ready = bool(snapshot.get("generated_at"))
        subregion_rows.append({
            "slug": subregion["slug"],
            "name": subregion["name"],
            "code": subregion.get("code"),
            "region_slug": subregion["region_slug"],
            "country": subregion.get("country"),
            "admin_type": subregion.get("admin_type", "local_authority"),
            "admin_level": subregion.get("admin_level"),
            "osm_relation_id": subregion.get("osm_relation_id"),
            "osm_boundary_source": subregion.get("osm_boundary_source"),
            "osm_boundary_end_date": subregion.get("osm_boundary_end_date"),
            "osm_boundary_name": subregion.get("osm_boundary_name"),
            "status": "ready" if ready else "awaiting_first_refresh",
            "generated_at": snapshot.get("generated_at"),
            "last_attempted_at": refresh_state.get("last_attempted_at", {}).get(key),
            "refresh_status": refresh_state.get("status", {}).get(key, "never_attempted"),
            "last_error": refresh_state.get("last_error", {}).get(key),
            "baseline_date": history.get("baseline_date"),
            "baseline_active_count": history.get("baseline_active_count"),
            "history_points": len(history.get("records", [])),
            "summary": snapshot.get("summary", {}),
        })

    active_total = totals["active_count"]
    coverage = []
    for field, keys in FIELDS.items():
        count = coverage_counts[field]
        coverage.append({"field": field, "label": field.replace("_", " ").title(), "count": count, "percentage": round(count * 100 / active_total, 1) if active_total else 0})
    history_regions = [{"history": h} for h in region_histories]
    combined_history = aggregate_history([{"history": h} for h in region_histories])
    latest_added_values = []
    latest_removed_values = []
    for history in region_histories:
        if history and not history[-1].get("is_baseline"):
            record = history[-1]
            if record.get("added_to_active_set") is not None:
                latest_added_values.append(int(record["added_to_active_set"]))
            if record.get("removed_from_active_set") is not None:
                latest_removed_values.append(int(record["removed_from_active_set"]))
    latest_added = sum(latest_added_values) if latest_added_values else None
    latest_removed = sum(latest_removed_values) if latest_removed_values else None
    overview = {
        "schema_version": 3,
        "generated_at": now_utc(),
        "subregion_catalogue": CONFIG.get("subregion_catalogue", {}),
        "region_count": len(CONFIG["regions"]),
        "ready_region_count": sum(r["status"] == "ready" for r in region_rows),
        "subregion_count": len(subregion_rows),
        "ready_subregion_count": sum(r["status"] == "ready" for r in subregion_rows),
        "subregions": subregion_rows,
        "summary": {**totals, "breakdowns": {"type": dict(type_counts)}, "coverage": coverage},
        "latest_added_to_active_set": latest_added,
        "latest_removed_from_active_set": latest_removed,
        "summary_quality": dict(quality_counts),
        "regions": region_rows,
        "history": combined_history,
    }
    write_json(OVERVIEW, overview)


def collect(area, scope="region"):
    """Collect a region or council-area subregion, preserving its last good snapshot."""
    state = read_json(REFRESH_STATE, {"schema_version": 1, "last_attempted_at": {}, "status": {}, "last_error": {}})
    state.setdefault("last_attempted_at", {})
    state.setdefault("status", {})
    state.setdefault("last_error", {})
    state_key = scope_state_key(area, scope)
    state["last_attempted_at"][state_key] = now_utc()
    state["status"][state_key] = "running"
    state["last_error"].pop(state_key, None)
    write_json(REFRESH_STATE, state)

    try:
        raw = fetch(area)
        elements = [e for item in raw.get("elements", []) if (e := normalise(item))]
        signs = [e for item in raw.get("elements", []) if (e := normalise_sign(item))]
        elements.sort(key=lambda e: (e["type"], e["id"]))
        signs.sort(key=lambda e: (e["type"], e["id"]))
        snapshot_path, history_path = scope_paths(area, scope)
        previous = read_json(snapshot_path, {})
        history = read_json(history_path, {"schema_version": 1, "records": []})
        minimum = int(CONFIG.get("minimum_expected_elements", 1))
        allow_empty_first_subregion = (
            scope == "subregion"
            and not elements
            and not previous.get("generated_at")
        )
        if len(elements) < minimum and not allow_empty_first_subregion:
            raise RuntimeError(
                f"{scope.title()} result contained {len(elements)} hydrants; "
                f"minimum expected is {minimum}. Previous snapshot retained."
            )
        summary = summarise(elements)
        previous_active_count = sum(e.get("status") == "active" for e in previous.get("elements", []))
        minimum_ratio = float(CONFIG.get("minimum_previous_count_ratio", 0.5))
        if previous.get("generated_at") and previous_active_count:
            minimum_count = math.ceil(previous_active_count * minimum_ratio)
            if summary["active_count"] < minimum_count:
                raise RuntimeError(
                    f"{scope.title()} result contained {summary['active_count']} active hydrants, "
                    f"below the {minimum_ratio:.0%} previous-count safeguard "
                    f"({minimum_count} of {previous_active_count}). Previous snapshot retained."
                )
        old_ids = {f'{e["type"]}/{e["id"]}' for e in previous.get("elements", []) if e.get("status") == "active"}
        new_ids = {f'{e["type"]}/{e["id"]}' for e in elements if e["status"] == "active"}
        baseline = not bool(previous.get("generated_at"))
        timestamp = now_utc()
        record = {
            "date": timestamp[:10],
            "active_count": summary["active_count"],
            "legacy_count": summary["legacy_count"],
            "disused_count": summary["disused_count"],
            "added_to_active_set": None if baseline else len(new_ids - old_ids),
            "removed_from_active_set": None if baseline else len(old_ids - new_ids),
            "is_baseline": baseline,
        }
        history = update_history(history, record, baseline)
        snapshot = {
            "schema_version": 3,
            "status": "ready",
            "scope": scope,
            "region": {
                "name": area["name"],
                "slug": area["slug"],
                "code": area.get("code"),
                "parent_region_slug": area.get("region_slug") if scope == "subregion" else None,
                "admin_type": area.get("admin_type") if scope == "subregion" else None,
                "osm_relation_id": area.get("osm_relation_id") if scope == "subregion" else None,
            },
            "generated_at": timestamp,
            "osm_data_timestamp": raw["osm3s"]["timestamp_osm_base"],
            "summary": summary,
            "elements": elements,
            "signs": signs,
        }
        write_json(snapshot_path, snapshot)
        write_json(history_path, history)
        state["status"][state_key] = "success"
        state["last_error"].pop(state_key, None)
        write_json(REFRESH_STATE, state)
        build_overview()
        print(f"Saved {len(elements)} hydrants and {len(signs)} signs for {area['name']}; {summary['active_count']} active hydrants.")
    except Exception as exc:
        state["status"][state_key] = "failed"
        state["last_error"][state_key] = str(exc)[:1000]
        write_json(REFRESH_STATE, state)
        try:
            build_overview()
        except Exception as overview_error:
            print(f"Could not rebuild overview after failed refresh: {overview_error}", flush=True)
        raise


def collect_all_regions():
    """Collect every configured region sequentially, preserving successes if some fail."""
    failures = []
    regions = CONFIG["regions"]
    for index, region in enumerate(regions):
        print(f"\n[{index + 1}/{len(regions)}] Collecting {region['name']} ({region['slug']})", flush=True)
        try:
            collect(region)
        except Exception as exc:
            failures.append((region["name"], str(exc)))
            print(f"FAILED: {region['name']}: {exc}", flush=True)
        if index < len(regions) - 1:
            time.sleep(float(CONFIG.get("query_pause_seconds", 2)))

    # Rebuild after the final attempt so failures are visible alongside retained snapshots.
    build_overview()
    if failures:
        details = "; ".join(f"{name}: {error}" for name, error in failures)
        raise RuntimeError(f"{len(failures)} of {len(regions)} regional collections failed. {details}")
    print(f"All {len(regions)} regions collected successfully.", flush=True)


def choose_subregion():
    """Choose the least recently attempted configured local-authority subregion."""
    subregions = CONFIG.get("subregions", [])
    if not subregions:
        raise RuntimeError("No local-authority subregions are configured.")
    state = read_json(REFRESH_STATE, {"last_attempted_at": {}})
    attempts = state.get("last_attempted_at", {})
    return min(subregions, key=lambda item: (attempts.get(scope_state_key(item, "subregion"), ""), subregions.index(item)))


def collect_subregions(subregions, scope_label):
    """Collect a selected list of local-authority areas sequentially, retaining successes."""
    if not subregions:
        raise RuntimeError(f"No local-authority areas are configured for {scope_label}.")
    failures = []
    for index, subregion in enumerate(subregions):
        print(f"\n[{index + 1}/{len(subregions)}] Collecting {subregion['name']} ({subregion['slug']})", flush=True)
        try:
            collect(subregion, scope="subregion")
        except Exception as exc:
            failures.append((subregion["name"], str(exc)))
            print(f"FAILED: {subregion['name']}: {exc}", flush=True)
        if index < len(subregions) - 1:
            time.sleep(float(CONFIG.get("query_pause_seconds", 2)))
    build_overview()
    if failures:
        details = "; ".join(f"{name}: {error}" for name, error in failures)
        raise RuntimeError(
            f"{len(failures)} of {len(subregions)} local-authority area collections failed in {scope_label}. {details}"
        )
    print(f"All {len(subregions)} local-authority areas collected successfully for {scope_label}.", flush=True)


def collect_all_subregions():
    """Collect every configured local-authority area sequentially."""
    collect_subregions(CONFIG.get("subregions", []), "the UK")


def collect_subregions_for_region(region_slug):
    """Collect all local-authority areas assigned to one ITL1 region."""
    region = next((item for item in CONFIG["regions"] if item["slug"] == region_slug), None)
    if region is None:
        raise ValueError(f"Unknown ITL1 region: {region_slug}")
    subregions = [item for item in CONFIG.get("subregions", []) if item["region_slug"] == region_slug]
    collect_subregions(subregions, region["name"])


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--region", choices=[r["slug"] for r in CONFIG["regions"]], help="Collect one specific ITL1 region.")
    selection.add_argument("--all-regions", action="store_true", help="Collect every configured ITL1 region sequentially.")
    selection.add_argument("--subregion", help="Collect one local-authority area by slug.")
    selection.add_argument("--subregions-for-region", choices=[r["slug"] for r in CONFIG["regions"]], help="Collect all local-authority areas within one ITL1 region.")
    selection.add_argument("--all-subregions", action="store_true", help="Collect all 361 local-authority areas sequentially.")
    args = parser.parse_args()
    if args.all_regions:
        collect_all_regions()
        return
    if args.all_subregions:
        collect_all_subregions()
        return
    if args.subregions_for_region:
        collect_subregions_for_region(args.subregions_for_region)
        return
    if args.subregion is not None:
        area = next((r for r in CONFIG["subregions"] if r["slug"] == args.subregion), None)
        if area is None:
            parser.error(f"Unknown local-authority area slug: {args.subregion!r}")
        print(f"Selected local-authority area: {area['name']} ({area['slug']})", flush=True)
        collect(area, scope="subregion")
        return
    region = next((r for r in CONFIG["regions"] if r["slug"] == args.region), None) if args.region else choose_region()
    print(f"Selected region: {region['name']} ({region['slug']})", flush=True)
    collect(region)


if __name__ == "__main__":
    main()
