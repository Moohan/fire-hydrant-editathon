#!/usr/bin/env python3
"""Privately compare an authorised hydrant reference export with an OSM snapshot.

This tool deliberately writes only to a git-ignored local directory. It does not
publish reference records, create OSM changesets, or prepare an upload layer.
"""
from __future__ import annotations
import argparse
import heapq
import json
import math
import os
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
REPOSITORY_ROOT = ROOT.resolve()
PUBLIC_SITE = ROOT / "site"
PRIVATE_DATA = ROOT / "private-data"
DEFAULT_OUTPUT = PRIVATE_DATA / "north-ayrshire" / "comparison.json"
EARTH_RADIUS_M = 6_371_008.8
MAX_MATCH_DISTANCE_M = 30.0
NEAR_DUPLICATE_DISTANCE_M = 2.0
SIGN_NEARBY_DISTANCE_M = 15.0


def read_json(path: Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Could not read valid JSON from {path}: {exc}") from exc


def _is_within(path: Path, parent: Path) -> bool:
    return path == parent or parent in path.parents


def validate_private_output(path: Path) -> Path:
    requested = path if path.is_absolute() else ROOT / path
    lexical_output = Path(os.path.abspath(requested))
    resolved_output = lexical_output.resolve()
    repository_root = REPOSITORY_ROOT.resolve()
    public_site = PUBLIC_SITE
    resolved_site = public_site.resolve()
    private_data = PRIVATE_DATA
    resolved_private_data = private_data.resolve()

    # Check before and after resolving symlinks. This prevents a private-data
    # symlink into site/ (or a site symlink into private-data/) bypassing the
    # publication boundary.
    if _is_within(lexical_output, public_site) or _is_within(resolved_output, resolved_site):
        raise ValueError("Reference comparison output must not be written inside, or resolve inside, the public site directory.")

    inside_repository = _is_within(lexical_output, repository_root) or _is_within(resolved_output, repository_root)
    inside_private_data = _is_within(lexical_output, private_data) and _is_within(resolved_output, resolved_private_data)
    if inside_repository and not inside_private_data:
        raise ValueError(
            "Repository-local reference comparison output must be inside the git-ignored private-data/ directory."
        )
    return resolved_output

def _validate_wgs84_crs(payload: dict):
    crs = payload.get("crs")
    if not crs:
        return
    name = str((crs.get("properties") or {}).get("name", "")).upper()
    if "4326" not in name and "CRS84" not in name:
        raise ValueError(
            f"Reference GeoJSON CRS is {name or 'unknown'}, not WGS84/EPSG:4326. "
            "Export or reproject the source to EPSG:4326 before comparison."
        )


def load_reference_points(path: Path, id_field: str = "UUID") -> list[dict]:
    payload = read_json(path)
    if payload.get("type") != "FeatureCollection" or not isinstance(payload.get("features"), list):
        raise ValueError("Reference input must be a GeoJSON FeatureCollection.")
    _validate_wgs84_crs(payload)
    points = []
    for index, feature in enumerate(payload["features"], start=1):
        geometry = feature.get("geometry") or {}
        coordinates = geometry.get("coordinates")
        if geometry.get("type") != "Point" or not isinstance(coordinates, list) or len(coordinates) < 2:
            raise ValueError(f"Reference feature {index} is not a GeoJSON Point.")
        try:
            lon, lat = float(coordinates[0]), float(coordinates[1])
        except (TypeError, ValueError) as exc:
            raise ValueError(f"Reference feature {index} has invalid coordinates.") from exc
        if not math.isfinite(lat) or not math.isfinite(lon) or not (-90 <= lat <= 90 and -180 <= lon <= 180):
            raise ValueError(f"Reference feature {index} has coordinates outside WGS84 bounds.")
        properties = feature.get("properties") or {}
        identifier = properties.get(id_field) or feature.get("id") or f"feature-{index}"
        points.append({"id": str(identifier), "lat": lat, "lon": lon})
    if not points:
        raise ValueError("Reference FeatureCollection contains no point features.")
    return points


def _valid_osm_point(item: dict) -> bool:
    lat, lon = item.get("lat"), item.get("lon")
    return (
        isinstance(lat, (int, float)) and not isinstance(lat, bool) and math.isfinite(lat)
        and isinstance(lon, (int, float)) and not isinstance(lon, bool) and math.isfinite(lon)
        and -90 <= lat <= 90 and -180 <= lon <= 180
    )


def load_osm_snapshot(path: Path) -> tuple[list[dict], list[dict], str | None]:
    payload = read_json(path)
    hydrants = [
        item for item in payload.get("elements", [])
        if item.get("status") in {"active", "legacy", "disused"} and _valid_osm_point(item)
    ]
    signs = [item for item in payload.get("signs", []) if _valid_osm_point(item)]
    return hydrants, signs, payload.get("osm_data_timestamp")


def distance_metres(a: dict, b: dict) -> float:
    """Great-circle distance between two WGS84 points."""
    radians = math.radians
    lat1, lat2 = radians(a["lat"]), radians(b["lat"])
    delta_lat = lat2 - lat1
    delta_lon = radians(b["lon"] - a["lon"])
    haversine = (
        math.sin(delta_lat / 2) ** 2
        + math.cos(lat1) * math.cos(lat2) * math.sin(delta_lon / 2) ** 2
    )
    haversine = min(1.0, max(0.0, haversine))
    return 2 * EARTH_RADIUS_M * math.atan2(math.sqrt(haversine), math.sqrt(1 - haversine))


def minimum_cost_matching(references: list[dict], hydrants: list[dict], max_distance: float = MAX_MATCH_DISTANCE_M) -> dict[int, tuple[int, float]]:
    """Maximum-cardinality, minimum-total-distance one-to-one matching."""
    ref_count, osm_count = len(references), len(hydrants)
    source = 0
    ref_start = 1
    osm_start = ref_start + ref_count
    sink = osm_start + osm_count
    graph: list[list[list[float | int]]] = [[] for _ in range(sink + 1)]

    def add_edge(start: int, end: int, capacity: int, cost: float):
        forward: list[float | int] = [end, len(graph[end]), capacity, cost]
        backward: list[float | int] = [start, len(graph[start]), 0, -cost]
        graph[start].append(forward)
        graph[end].append(backward)
        return forward

    pair_edges = {}
    for ref_index, reference in enumerate(references):
        add_edge(source, ref_start + ref_index, 1, 0.0)
        for osm_index, hydrant in enumerate(hydrants):
            distance = distance_metres(reference, hydrant)
            if distance <= max_distance:
                edge = add_edge(ref_start + ref_index, osm_start + osm_index, 1, distance)
                pair_edges[(ref_index, osm_index)] = (edge, distance)
    for osm_index in range(osm_count):
        add_edge(osm_start + osm_index, sink, 1, 0.0)

    node_count = len(graph)
    potential = [0.0] * node_count
    while True:
        distances = [math.inf] * node_count
        previous: list[tuple[int, int] | None] = [None] * node_count
        distances[source] = 0.0
        queue = [(0.0, source)]
        while queue:
            current_distance, node = heapq.heappop(queue)
            if current_distance > distances[node] + 1e-12:
                continue
            for edge_index, edge in enumerate(graph[node]):
                target, _, capacity, cost = edge
                if capacity <= 0:
                    continue
                reduced_cost = float(cost) + potential[node] - potential[int(target)]
                candidate = current_distance + max(0.0, reduced_cost)
                if candidate + 1e-12 < distances[int(target)]:
                    distances[int(target)] = candidate
                    previous[int(target)] = (node, edge_index)
                    heapq.heappush(queue, (candidate, int(target)))
        if not math.isfinite(distances[sink]):
            break
        for node, distance in enumerate(distances):
            if math.isfinite(distance):
                potential[node] += distance
        node = sink
        while node != source:
            step = previous[node]
            if step is None:
                raise RuntimeError("Incomplete augmenting path in reference matching.")
            parent, edge_index = step
            edge = graph[parent][edge_index]
            edge[2] = int(edge[2]) - 1
            reverse = graph[node][int(edge[1])]
            reverse[2] = int(reverse[2]) + 1
            node = parent

    return {
        ref_index: (osm_index, distance)
        for (ref_index, osm_index), (edge, distance) in pair_edges.items()
        if edge[2] == 0
    }


def nearby_reference_ids(references: list[dict], radius: float = NEAR_DUPLICATE_DISTANCE_M) -> dict[int, list[str]]:
    nearby = {index: [] for index in range(len(references))}
    for left in range(len(references)):
        for right in range(left + 1, len(references)):
            if distance_metres(references[left], references[right]) <= radius:
                nearby[left].append(references[right]["id"])
                nearby[right].append(references[left]["id"])
    return nearby


def nearest_point(reference: dict, points: list[dict]) -> tuple[dict | None, float | None]:
    if not points:
        return None, None
    point, distance = min(((point, distance_metres(reference, point)) for point in points), key=lambda item: item[1])
    return point, distance


def compare(reference_points: list[dict], hydrants: list[dict], signs: list[dict]) -> dict:
    matches = minimum_cost_matching(reference_points, hydrants)
    nearby_refs = nearby_reference_ids(reference_points)
    records = []
    counts = {
        "probable_match": 0,
        "ambiguous_match": 0,
        "offset_or_multiple_hydrants_check": 0,
        "candidate_omission": 0,
        "reference_near_duplicate": 0,
        "sign_nearby": 0,
    }
    for index, reference in enumerate(reference_points):
        match = matches.get(index)
        nearest_hydrant, nearest_hydrant_distance = nearest_point(reference, hydrants)
        nearest_sign, nearest_sign_distance = nearest_point(reference, signs)
        if match:
            osm_index, distance = match
            if distance <= 5:
                classification = "probable_match"
            elif distance <= 15:
                classification = "ambiguous_match"
            else:
                classification = "offset_or_multiple_hydrants_check"
        else:
            osm_index, distance = None, None
            classification = (
                "offset_or_multiple_hydrants_check"
                if nearest_hydrant_distance is not None and nearest_hydrant_distance <= MAX_MATCH_DISTANCE_M
                else "candidate_omission"
            )
        sign_nearby = nearest_sign_distance is not None and nearest_sign_distance <= SIGN_NEARBY_DISTANCE_M
        duplicate_ids = nearby_refs[index]
        counts[classification] += 1
        if duplicate_ids:
            counts["reference_near_duplicate"] += 1
        if sign_nearby:
            counts["sign_nearby"] += 1
        records.append({
            "reference_id": reference["id"],
            "lat": reference["lat"],
            "lon": reference["lon"],
            "classification": classification,
            "matched_osm_object": (
                f"{hydrants[osm_index]['type']}/{hydrants[osm_index]['id']}" if osm_index is not None else None
            ),
            "matched_distance_m": round(distance, 2) if distance is not None else None,
            "nearest_osm_distance_m": round(nearest_hydrant_distance, 2) if nearest_hydrant_distance is not None else None,
            "nearest_sign_object": (
                f"{nearest_sign['type']}/{nearest_sign['id']}" if sign_nearby and nearest_sign else None
            ),
            "nearest_sign_distance_m": round(nearest_sign_distance, 2) if nearest_sign_distance is not None else None,
            "near_duplicate_reference_ids": duplicate_ids,
            "review_note": (
                "A sign is mapped nearby; locate the physical cover before adding anything."
                if sign_nearby else
                "Candidate omission for field verification; do not add from the reference point alone."
                if classification == "candidate_omission" else
                "Check positional offset and whether more than one physical hydrant is present."
                if classification == "offset_or_multiple_hydrants_check" else
                "Check the mapped object and reference point on the ground."
            ),
        })
    return {
        "summary": {
            "reference_record_count": len(reference_points),
            "osm_hydrant_objects_compared": len(hydrants),
            "osm_sign_objects_compared": len(signs),
            **{f"{key}_count": value for key, value in counts.items()},
            "coverage_percentage": None,
            "coverage_note": "No coverage percentage is calculated: source completeness and operational scope are unverified.",
        },
        "records": records,
        "publication_status": "private_only_pending_licence_and_provenance_clearance",
        "osm_prefill_enabled": False,
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reference-file", required=True, type=Path, help="Authorised GeoJSON export in WGS84/EPSG:4326.")
    parser.add_argument("--osm-snapshot", required=True, type=Path, help="Regional or subregional OSM snapshot JSON.")
    parser.add_argument("--source-version", required=True, help="Exact source release/date used for this comparison.")
    parser.add_argument("--id-field", default="UUID", help="Reference GeoJSON property used as the stable source record ID.")
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="Repository-local output must be under git-ignored private-data/; external paths are also allowed.")
    args = parser.parse_args()

    output = validate_private_output(args.output if args.output.is_absolute() else ROOT / args.output)
    references = load_reference_points(args.reference_file, args.id_field)
    hydrants, signs, osm_timestamp = load_osm_snapshot(args.osm_snapshot)
    result = compare(references, hydrants, signs)
    result["source"] = {
        "name": "North Ayrshire Council Fire Hydrants 2026",
        "version": args.source_version,
        "reference_file_name": args.reference_file.name,
        "osm_data_timestamp": osm_timestamp,
        "comparison_generated_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z"),
        "matching": {
            "maximum_match_distance_m": MAX_MATCH_DISTANCE_M,
            "near_duplicate_review_distance_m": NEAR_DUPLICATE_DISTANCE_M,
            "sign_nearby_review_distance_m": SIGN_NEARBY_DISTANCE_M,
            "method": "maximum-cardinality, minimum-total-distance one-to-one matching",
        },
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), "summary": result["summary"]}, indent=2))


if __name__ == "__main__":
    main()
