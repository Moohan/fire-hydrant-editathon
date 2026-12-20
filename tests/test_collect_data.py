import importlib.util
import json
import sys
import unittest
from io import BytesIO
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from urllib.error import HTTPError

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "collect_data.py"
spec = importlib.util.spec_from_file_location("collector", SCRIPT)
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)


class FakeResponse:
    def __init__(self, content):
        self.content = content
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return False
    def read(self):
        return self.content


class CollectorTests(unittest.TestCase):
    def setUp(self):
        self.region = collector.CONFIG["regions"][0]
        self.payload = {"elements": [{"type": "area", "id": self.region["area_id"]}], "osm3s": {"timestamp_osm_base": "2026-12-19T01:00:00Z"}}

    def test_all_twelve_itl1_regions_are_configured(self):
        regions = collector.CONFIG["regions"]
        self.assertEqual(len(regions), 12)
        self.assertEqual(len({r["slug"] for r in regions}), 12)
        self.assertEqual(len({r["area_id"] for r in regions}), 12)

    def test_complete_ons_local_authority_catalogue_is_configured(self):
        subregions = collector.CONFIG["subregions"]
        self.assertEqual(len(subregions), 361)
        self.assertEqual(len({item["slug"] for item in subregions}), 361)
        self.assertEqual(len({item["code"] for item in subregions}), 361)
        self.assertEqual(len({item["osm_relation_id"] for item in subregions}), 361)
        self.assertEqual(len({item["area_id"] for item in subregions}), 361)
        region_slugs = {item["slug"] for item in collector.CONFIG["regions"]}
        self.assertTrue(all(item["region_slug"] in region_slugs for item in subregions))
        self.assertTrue(all(item["area_id"] == 3600000000 + item["osm_relation_id"] for item in subregions))
        self.assertEqual(
            {country: sum(item["country"] == country for item in subregions)
             for country in ("England", "Scotland", "Wales", "Northern Ireland")},
            {"England": 296, "Scotland": 32, "Wales": 22, "Northern Ireland": 11},
        )

    def test_local_authority_types_preserve_national_terminology_and_osm_levels(self):
        subregions = {item["slug"]: item for item in collector.CONFIG["subregions"]}
        self.assertEqual(subregions["north-ayrshire"]["admin_type"], "council_area")
        self.assertEqual(subregions["north-ayrshire"]["admin_level"], 6)
        self.assertEqual(subregions["north-ayrshire"]["osm_relation_id"], 1910014)
        self.assertEqual(subregions["cardiff"]["admin_type"], "principal_area")
        self.assertEqual(subregions["cardiff"]["admin_level"], 6)
        self.assertEqual(subregions["belfast"]["admin_type"], "local_government_district")
        self.assertEqual(subregions["belfast"]["admin_level"], 7)
        self.assertEqual(subregions["camden"]["admin_type"], "inner_london_borough")
        self.assertEqual(subregions["camden"]["admin_level"], 8)
        self.assertEqual(collector.CONFIG["subregion_catalogue"]["area_count"], 361)
        self.assertEqual(subregions["rutland"]["admin_type"], "unitary_authority")
        self.assertEqual(subregions["rutland"]["admin_level"], 6)
        catalogue = collector.CONFIG["subregion_catalogue"]
        self.assertIn("local-authority-districts-december-2025-boundaries-uk-bfe", catalogue["source_url"])
        self.assertNotEqual(catalogue["source_url"], catalogue["crosswalk_url"])
        lookup = collector.CONFIG["subregion_catalogue"]["osm_relation_lookup"]
        self.assertEqual(lookup["matched_by_ref_gss"] + lookup["verified_existing_relation_fallbacks"] + lookup["northern_ireland_relations_from_parent_boundary_query"], 361)

    def test_ended_osm_boundary_relations_are_retained_as_review_metadata(self):
        subregions = collector.CONFIG["subregions"]
        ended = [item for item in subregions if item.get("osm_boundary_end_date")]
        self.assertTrue(ended)
        self.assertTrue(all(item["osm_boundary_end_date"] for item in ended))

    def test_scheduler_selects_unattempted_then_oldest_region(self):
        with TemporaryDirectory() as tmp:
            state_path = Path(tmp) / "refresh-state.json"
            attempted = {r["slug"]: f"2026-12-19T{index:02d}:00:00Z" for index, r in enumerate(collector.CONFIG["regions"])}
            attempted.pop(collector.CONFIG["regions"][4]["slug"])
            state_path.write_text(json.dumps({"last_attempted_at": attempted}))
            with patch.object(collector, "REFRESH_STATE", state_path):
                self.assertEqual(collector.choose_region()["slug"], collector.CONFIG["regions"][4]["slug"])
                attempted[collector.CONFIG["regions"][4]["slug"]] = "2026-12-19T11:00:00Z"
                attempted[collector.CONFIG["regions"][2]["slug"]] = "2026-12-18T11:00:00Z"
                state_path.write_text(json.dumps({"last_attempted_at": attempted}))
                self.assertEqual(collector.choose_region()["slug"], collector.CONFIG["regions"][2]["slug"])

    def test_collect_all_regions_runs_sequentially_and_continues_after_failure(self):
        regions = collector.CONFIG["regions"]
        visited = []
        def fake_collect(region):
            visited.append(region["slug"])
            if region is regions[1]:
                raise RuntimeError("temporary provider failure")
        with patch.object(collector, "collect", side_effect=fake_collect), patch.object(collector.time, "sleep") as pause, patch.object(collector, "build_overview") as overview:
            with self.assertRaisesRegex(RuntimeError, "1 of 12 regional collections failed"):
                collector.collect_all_regions()
        self.assertEqual(visited, [r["slug"] for r in regions])
        self.assertEqual(pause.call_count, len(regions) - 1)
        overview.assert_called_once()

    def test_collect_subregions_for_region_only_collects_matching_parent_sequentially(self):
        scotland = [item for item in collector.CONFIG["subregions"] if item["region_slug"] == "scotland"]
        visited = []
        def fake_collect(item, scope):
            visited.append((item["slug"], scope))
        with patch.object(collector, "collect", side_effect=fake_collect), \
             patch.object(collector.time, "sleep") as pause, \
             patch.object(collector, "build_overview") as overview:
            collector.collect_subregions_for_region("scotland")
        self.assertEqual(len(visited), 32)
        self.assertEqual({slug for slug, _ in visited}, {item["slug"] for item in scotland})
        self.assertTrue(all(scope == "subregion" for _, scope in visited))
        self.assertEqual(pause.call_count, 31)
        overview.assert_called_once()

    def test_collect_subregions_for_unknown_region_fails_without_collection(self):
        with patch.object(collector, "collect") as collect:
            with self.assertRaisesRegex(ValueError, "Unknown ITL1 region"):
                collector.collect_subregions_for_region("not-a-region")
        collect.assert_not_called()

    def test_query_targets_only_selected_region_and_all_status_tags(self):
        query = collector.query_text(self.region)
        self.assertIn(f"area({self.region['area_id']})", query)
        self.assertIn("nwr(area.region)", query)
        self.assertEqual(query.count("nwr(area.region)"), 5)
        for key in ("emergency", "amenity", "disused:emergency"):
            self.assertIn(f'["{key}"="fire_hydrant"]', query)
        self.assertIn('["emergency"="fire_hydrant_sign"]', query)
        self.assertIn('["indication:emergency"="fire_hydrant"]', query)
        self.assertNotIn("query_bounds", query)

    def test_subregion_collection_writes_separate_snapshot_and_signs(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            subregion = next(item for item in collector.CONFIG["subregions"] if item["slug"] == "north-ayrshire")
            config = dict(collector.CONFIG)
            config["regions"] = [collector.CONFIG["regions"][0]]
            config["subregions"] = [subregion]
            raw = {
                "osm3s": {"timestamp_osm_base": "2026-12-20T10:00:00Z"},
                "elements": [
                    {"type": "area", "id": subregion["area_id"]},
                    {"type": "node", "id": 1, "lat": 55.6, "lon": -4.7, "tags": {"emergency": "fire_hydrant", "fire_hydrant:type": "underground"}},
                    {"type": "node", "id": 2, "lat": 55.6001, "lon": -4.7, "tags": {"emergency": "fire_hydrant_sign"}},
                ],
            }
            with patch.object(collector, "DATA", data), \
                 patch.object(collector, "REGION_DATA", data / "regions"), \
                 patch.object(collector, "SUBREGION_DATA", data / "subregions"), \
                 patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), \
                 patch.object(collector, "OVERVIEW", data / "overview.json"), \
                 patch.object(collector, "CONFIG", config), \
                 patch.object(collector, "now_utc", return_value="2026-12-20T10:01:00Z"), \
                 patch.object(collector, "fetch", return_value=raw):
                collector.collect(subregion, scope="subregion")
                snapshot_path, history_path = collector.subregion_paths(subregion)
                snapshot = json.loads(snapshot_path.read_text())
                state = json.loads((data / "refresh-state.json").read_text())
                overview = json.loads((data / "overview.json").read_text())
                history_exists = history_path.exists()
        self.assertEqual(snapshot["scope"], "subregion")
        self.assertEqual(snapshot["region"]["parent_region_slug"], "scotland")
        self.assertEqual(len(snapshot["elements"]), 1)
        self.assertEqual(snapshot["signs"][0]["type"], "node")
        self.assertEqual(state["status"]["subregion:north-ayrshire"], "success")
        self.assertEqual(overview["subregions"][0]["summary"]["active_count"], 1)
        self.assertTrue(history_exists)

    def test_first_empty_local_authority_collection_establishes_zero_baseline(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            subregion = next(item for item in collector.CONFIG["subregions"] if item["slug"] == "isles-of-scilly")
            config = dict(collector.CONFIG)
            config["subregions"] = [subregion]
            raw = {
                "osm3s": {"timestamp_osm_base": "2026-12-20T14:21:35Z"},
                "elements": [{"type": "area", "id": subregion["area_id"]}],
            }
            with patch.object(collector, "DATA", data), \
                 patch.object(collector, "REGION_DATA", data / "regions"), \
                 patch.object(collector, "SUBREGION_DATA", data / "subregions"), \
                 patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), \
                 patch.object(collector, "OVERVIEW", data / "overview.json"), \
                 patch.object(collector, "CONFIG", config), \
                 patch.object(collector, "now_utc", return_value="2026-12-20T14:22:00Z"), \
                 patch.object(collector, "fetch", return_value=raw):
                collector.collect(subregion, scope="subregion")
                snapshot_path, history_path = collector.subregion_paths(subregion)
                snapshot = json.loads(snapshot_path.read_text())
                history = json.loads(history_path.read_text())
                state = json.loads((data / "refresh-state.json").read_text())
            self.assertEqual(snapshot["summary"]["active_count"], 0)
            self.assertEqual(snapshot["elements"], [])
            self.assertEqual(snapshot["osm_data_timestamp"], raw["osm3s"]["timestamp_osm_base"])
            self.assertEqual(history["baseline_active_count"], 0)
            self.assertEqual(history["records"][0]["active_count"], 0)
            self.assertTrue(history["records"][0]["is_baseline"])
            self.assertEqual(state["status"]["subregion:isles-of-scilly"], "success")

    def test_empty_first_regional_collection_is_still_rejected(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            raw = {
                "osm3s": {"timestamp_osm_base": "2026-12-20T14:21:35Z"},
                "elements": [{"type": "area", "id": self.region["area_id"]}],
            }
            with patch.object(collector, "DATA", data), \
                 patch.object(collector, "REGION_DATA", data / "regions"), \
                 patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), \
                 patch.object(collector, "OVERVIEW", data / "overview.json"), \
                 patch.object(collector, "CONFIG", {**collector.CONFIG, "regions": [self.region]}), \
                 patch.object(collector, "now_utc", return_value="2026-12-20T14:22:00Z"), \
                 patch.object(collector, "fetch", return_value=raw):
                with self.assertRaisesRegex(RuntimeError, "minimum expected is 1"):
                    collector.collect(self.region)

    def test_empty_subregion_argument_is_rejected(self):
        with patch.object(sys, "argv", ["collect_data.py", "--subregion", ""]), \
             patch.object(collector, "choose_region") as choose_region:
            with self.assertRaises(SystemExit) as raised:
                collector.main()
        self.assertEqual(raised.exception.code, 2)
        choose_region.assert_not_called()

    def test_normalise_sign_keeps_signs_out_of_the_hydrant_register(self):
        item = {"type": "node", "id": 4, "lat": 55.6, "lon": -4.7, "tags": {"emergency": "fire_hydrant_sign", "user": "private"}}
        sign = collector.normalise_sign(item)
        self.assertEqual(sign["tags"]["emergency"], "fire_hydrant_sign")
        self.assertNotIn("user", sign["tags"])
        self.assertIsNone(collector.normalise(item))

    def test_fetch_returns_one_regional_query(self):
        success = FakeResponse(json.dumps(self.payload).encode())
        with patch.object(collector, "urlopen", return_value=success) as request:
            result = collector.fetch(self.region)
        self.assertEqual(result["elements"][0]["type"], "area")
        self.assertEqual(request.call_count, 1)

    def test_fetch_falls_back_after_endpoint_failure(self):
        error = HTTPError("https://example.test", 502, "Bad Gateway", {}, BytesIO(b"gateway timeout"))
        success = FakeResponse(json.dumps(self.payload).encode())
        config = dict(collector.CONFIG)
        config["overpass_endpoints"] = ["https://primary.test/api/interpreter", "https://fallback.test/api/interpreter"]
        with patch.object(collector, "CONFIG", config), patch.object(collector, "urlopen", side_effect=[error, success]) as request:
            result = collector.fetch(self.region)
        self.assertEqual(result["elements"][0]["type"], "area")
        self.assertEqual(request.call_count, 2)

    def test_missing_osm_timestamp_triggers_provider_fallback(self):
        invalid = FakeResponse(json.dumps({"elements": [{"type": "area", "id": self.region["area_id"]}]}).encode())
        success = FakeResponse(json.dumps(self.payload).encode())
        config = dict(collector.CONFIG)
        config["overpass_endpoints"] = ["https://primary.test/api/interpreter", "https://fallback.test/api/interpreter"]
        with patch.object(collector, "CONFIG", config), patch.object(collector, "urlopen", side_effect=[invalid, success]):
            self.assertEqual(collector.fetch(self.region)["elements"][0]["type"], "area")

    def test_missing_regional_area_triggers_provider_fallback(self):
        invalid = FakeResponse(json.dumps({"elements": [], "osm3s": {"timestamp_osm_base": "2026-12-19T01:00:00Z"}}).encode())
        success = FakeResponse(json.dumps(self.payload).encode())
        config = dict(collector.CONFIG)
        config["overpass_endpoints"] = ["https://primary.test/api/interpreter", "https://fallback.test/api/interpreter"]
        with patch.object(collector, "CONFIG", config), patch.object(collector, "urlopen", side_effect=[invalid, success]):
            self.assertEqual(collector.fetch(self.region)["elements"][0]["type"], "area")

    def test_normalise_preserves_only_allow_listed_tags(self):
        item = {"type": "node", "id": 1, "lat": 53.5, "lon": -1.2, "tags": {"emergency": "fire_hydrant", "ref": "H1", "user": "private"}}
        result = collector.normalise(item)
        self.assertEqual(result["status"], "active")
        self.assertEqual(result["tags"]["ref"], "H1")
        self.assertNotIn("user", result["tags"])

    def test_region_baselines_are_independent_and_failed_attempt_does_not_write_snapshot(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            config = dict(collector.CONFIG)
            config["regions"] = [self.region]
            with patch.object(collector, "DATA", data), patch.object(collector, "REGION_DATA", data / "regions"), patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), patch.object(collector, "OVERVIEW", data / "overview.json"), patch.object(collector, "CONFIG", config), patch.object(collector, "now_utc", return_value="2026-12-19T01:00:00Z"), patch.object(collector, "fetch", side_effect=RuntimeError("failed")):
                with self.assertRaisesRegex(RuntimeError, "failed"):
                    collector.collect(self.region)
            state = json.loads((data / "refresh-state.json").read_text())
            self.assertIn(self.region["slug"], state["last_attempted_at"])
            self.assertEqual(state["status"][self.region["slug"]], "failed")
            self.assertEqual(state["last_error"][self.region["slug"]], "failed")
            snapshot = data / "regions" / self.region["slug"] / "snapshot.json"
            self.assertFalse(snapshot.exists())
            overview = json.loads((data / "overview.json").read_text())
            self.assertEqual(overview["regions"][0]["refresh_status"], "failed")

    def test_overview_aggregates_regional_summaries(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            config = dict(collector.CONFIG)
            config["regions"] = [self.region]
            with patch.object(collector, "DATA", data), patch.object(collector, "REGION_DATA", data / "regions"), patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), patch.object(collector, "OVERVIEW", data / "overview.json"), patch.object(collector, "CONFIG", config), patch.object(collector, "now_utc", return_value="2026-12-19T01:00:00Z"):
                snapshot, history = collector.region_paths(self.region)
                collector.write_json(snapshot, {"generated_at": "2026-12-19T01:00:00Z", "summary": {"active_count": 10, "legacy_count": 2, "disused_count": 1, "breakdowns": {"type": {"pillar": 10}}, "coverage": [{"field": "type", "count": 8} ]}})
                collector.write_json(history, {"records": [{"date": "2026-12-19", "active_count": 10, "legacy_count": 2, "disused_count": 1, "added_to_active_set": None}]})
                collector.build_overview()
                overview = json.loads((data / "overview.json").read_text())
        self.assertEqual(overview["summary"]["active_count"], 10)
        self.assertEqual(overview["ready_region_count"], 1)

    def test_diameter_units_default_to_mm_and_explicit_inches_are_converted(self):
        self.assertEqual(collector.diameter_millimetres("100"), 100.0)
        self.assertEqual(collector.diameter_millimetres("100 mm"), 100.0)
        self.assertEqual(collector.diameter_millimetres('4"'), 101.6)
        self.assertEqual(collector.diameter_millimetres("4 in"), 101.6)
        self.assertEqual(collector.diameter_millimetres("3''"), 76.2)
        self.assertTrue(collector.possible_legacy_inch_value("4"))
        self.assertTrue(collector.possible_legacy_inch_value("4,5"))
        self.assertFalse(collector.possible_legacy_inch_value("4 mm"))
        self.assertFalse(collector.possible_legacy_inch_value("100"))
        self.assertIsNone(collector.diameter_millimetres("prob 75"))
        self.assertIsNone(collector.diameter_millimetres("100;75"))

    def test_quality_summary_flags_missing_and_unusual_values_and_co_located_objects(self):
        items = [
            {"type": "node", "id": 1, "lat": None, "lon": None, "status": "active", "tags": {"emergency": "fire_hydrant"}},
            {"type": "node", "id": 2, "lat": 53.0, "lon": -1.0, "status": "active", "tags": {"emergency": "fire_hydrant", "fire_hydrant:type": "Nottingham Vertical", "fire_hydrant:position": "street", "fire_hydrant:diameter": "prob 75"}},
            {"type": "node", "id": 3, "lat": 53.0, "lon": -1.0, "status": "active", "tags": {"emergency": "fire_hydrant", "fire_hydrant:diameter:signed": "no"}},
            {"type": "node", "id": 4, "lat": 53.2, "lon": -1.0, "status": "active", "tags": {"emergency": "fire_hydrant", "fire_hydrant:type": "underground", "fire_hydrant:position": "sidewalk", "fire_hydrant:diameter": "4"}},
            {"type": "node", "id": 5, "lat": 53.1, "lon": -1.0, "status": "legacy", "tags": {"amenity": "fire_hydrant"}},
        ]
        result = collector.quality_summary(items)
        self.assertEqual(result["missing_type_count"], 2)
        self.assertEqual(result["missing_coordinates_count"], 1)
        self.assertEqual(result["missing_position_count"], 2)
        self.assertEqual(result["missing_diameter_count"], 1)
        self.assertEqual(result["diameter_unreadable_count"], 1)
        self.assertEqual(result["nonstandard_type_count"], 1)
        self.assertEqual(result["nonstandard_position_count"], 1)
        self.assertEqual(result["ambiguous_diameter_count"], 1)
        self.assertEqual(result["possible_inch_value_count"], 1)
        self.assertEqual(result["co_located_group_count"], 1)
        self.assertEqual(result["co_located_object_count"], 2)

    def test_update_history_preserves_same_day_baseline(self):
        history = {"baseline_date": "2026-12-19", "baseline_active_count": 10, "records": [
            {"date": "2026-12-19", "active_count": 10, "added_to_active_set": None, "removed_from_active_set": None, "is_baseline": True}
        ]}
        next_record = {"date": "2026-12-19", "active_count": 12, "added_to_active_set": 2, "removed_from_active_set": 0, "is_baseline": False}
        result = collector.update_history(history, next_record, False)
        self.assertEqual(result["baseline_active_count"], 10)
        self.assertEqual(len(result["records"]), 1)
        self.assertTrue(result["records"][0]["is_baseline"])
        self.assertIsNone(result["records"][0]["added_to_active_set"])

    def test_update_history_repairs_missing_baseline_metadata(self):
        history = {"baseline_date": "2026-12-19", "baseline_active_count": None, "records": [
            {"date": "2026-12-19", "active_count": 797, "added_to_active_set": 0, "removed_from_active_set": 0, "is_baseline": False}
        ]}
        result = collector.update_history(history, {"date": "2026-12-20", "active_count": 800, "added_to_active_set": 3, "removed_from_active_set": 0, "is_baseline": False}, False)
        self.assertEqual(result["baseline_active_count"], 797)
        self.assertTrue(result["records"][0]["is_baseline"])
        self.assertIsNone(result["records"][0]["added_to_active_set"])
        self.assertEqual(len(result["records"]), 2)

    def test_count_drop_safeguard_keeps_previous_snapshot(self):
        with TemporaryDirectory() as tmp:
            data = Path(tmp)
            config = dict(collector.CONFIG)
            config["regions"] = [self.region]
            snapshot_path = data / "regions" / self.region["slug"] / "snapshot.json"
            previous_elements = [
                {"type": "node", "id": index, "lat": 53.0, "lon": -1.0, "status": "active", "tags": {"emergency": "fire_hydrant"}}
                for index in range(1, 11)
            ]
            collector.write_json(snapshot_path, {"generated_at": "2026-12-18T01:00:00Z", "elements": previous_elements})
            raw = {
                "osm3s": {"timestamp_osm_base": "2026-12-19T01:00:00Z"},
                "elements": [
                    {"type": "node", "id": 99, "lat": 53.0, "lon": -1.0, "tags": {"emergency": "fire_hydrant"}}
                ],
            }
            with patch.object(collector, "DATA", data), patch.object(collector, "REGION_DATA", data / "regions"), patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), patch.object(collector, "OVERVIEW", data / "overview.json"), patch.object(collector, "CONFIG", config), patch.object(collector, "now_utc", return_value="2026-12-19T02:00:00Z"), patch.object(collector, "fetch", return_value=raw):
                with self.assertRaisesRegex(RuntimeError, "previous-count safeguard"):
                    collector.collect(self.region)
            saved = json.loads(snapshot_path.read_text())
            self.assertEqual(len(saved["elements"]), 10)

    def test_count_drop_safeguard_rounds_half_threshold_up_for_small_baselines(self):
        cases = ((1, 0, 1), (3, 1, 2), (5, 2, 3))
        for previous_count, rejected_count, expected_minimum in cases:
            with self.subTest(previous_count=previous_count):
                with TemporaryDirectory() as tmp:
                    data = Path(tmp)
                    snapshot_path = data / "regions" / self.region["slug"] / "snapshot.json"
                    previous_elements = [
                        {"type": "node", "id": index, "lat": 53.0, "lon": -1.0,
                         "status": "active", "tags": {"emergency": "fire_hydrant"}}
                        for index in range(1, previous_count + 1)
                    ]
                    collector.write_json(snapshot_path, {
                        "generated_at": "2026-12-18T01:00:00Z",
                        "elements": previous_elements,
                    })
                    raw_elements = [
                        {"type": "node", "id": 100 + index, "lat": 53.0, "lon": -1.0,
                         "tags": {"emergency": "fire_hydrant"}}
                        for index in range(rejected_count)
                    ]
                    # Keep the normalised response above the one-object minimum when
                    # testing a zero-active result against a one-object baseline.
                    while len(raw_elements) < 1:
                        raw_elements.append({
                            "type": "node", "id": 200, "lat": 53.0, "lon": -1.0,
                            "tags": {"amenity": "fire_hydrant"},
                        })
                    raw = {
                        "osm3s": {"timestamp_osm_base": "2026-12-19T01:00:00Z"},
                        "elements": [{"type": "area", "id": self.region["area_id"]}, *raw_elements],
                    }
                    config = {**collector.CONFIG, "regions": [self.region]}
                    with patch.object(collector, "DATA", data), \\
                         patch.object(collector, "REGION_DATA", data / "regions"), \\
                         patch.object(collector, "REFRESH_STATE", data / "refresh-state.json"), \\
                         patch.object(collector, "OVERVIEW", data / "overview.json"), \\
                         patch.object(collector, "CONFIG", config), \\
                         patch.object(collector, "now_utc", return_value="2026-12-19T02:00:00Z"), \\
                         patch.object(collector, "fetch", return_value=raw):
                        with self.assertRaisesRegex(
                            RuntimeError,
                            f"previous-count safeguard \\({expected_minimum} of {previous_count}\\)",
                        ):
                            collector.collect(self.region)
                    saved = json.loads(snapshot_path.read_text())
                    self.assertEqual(len(saved["elements"]), previous_count)

    def test_summarise_uses_active_denominator(self):
        items = [
            {"status": "active", "tags": {"fire_hydrant:type": "pillar"}},
            {"status": "active", "tags": {}},
            {"status": "legacy", "tags": {"amenity": "fire_hydrant"}},
        ]
        result = collector.summarise(items)
        self.assertEqual(result["active_count"], 2)
        self.assertEqual(next(x for x in result["coverage"] if x["field"] == "type")["percentage"], 50.0)


if __name__ == "__main__":
    unittest.main()
