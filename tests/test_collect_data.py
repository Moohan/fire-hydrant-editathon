import importlib.util
import json
import unittest
from io import BytesIO
from pathlib import Path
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
    def test_query_tiles_cover_bounds_with_overlap(self):
        tiles = collector.query_tiles()
        bounds = collector.CONFIG["query_bounds"]
        self.assertEqual(len(tiles), 4)
        self.assertEqual(min(tile[0] for tile in tiles), bounds["south"])
        self.assertEqual(max(tile[2] for tile in tiles), bounds["north"])
        self.assertEqual(min(tile[1] for tile in tiles), bounds["west"])
        self.assertEqual(max(tile[3] for tile in tiles), bounds["east"])
        self.assertGreater(tiles[0][2], tiles[2][0])
        self.assertGreater(tiles[0][3], tiles[1][1])

    def test_query_uses_area_and_bbox_filters_for_all_tag_variants(self):
        bbox = collector.query_tiles()[0]
        query = collector.query_text(bbox)
        self.assertIn('area["ISO3166-1"="GB"]', query)
        self.assertIn("nwr(area.searchArea)(49.500000,-8.700000,", query)
        for key in ("emergency", "amenity", "disused:emergency"):
            self.assertIn(f'["{key}"="fire_hydrant"];', query)
        self.assertIn("out center;", query)
        self.assertNotIn("out meta", query)

    def test_fetch_combines_tiles_and_deduplicates_objects(self):
        element = {"type": "node", "id": 12, "lat": 53.5, "lon": -1.2, "tags": {"emergency": "fire_hydrant"}}
        payloads = [
            FakeResponse(json.dumps({"elements": [element], "osm3s": {"timestamp_osm_base": "2026-12-19T01:00:00Z"}}).encode())
            for _ in range(4)
        ]
        with patch.object(collector, "urlopen", side_effect=payloads) as request, \
             patch.object(collector.time, "sleep") as sleep:
            result = collector.fetch()
        self.assertEqual(request.call_count, 4)
        self.assertEqual(len(result["elements"]), 1)
        self.assertEqual(result["osm3s"]["timestamp_osm_base"], "2026-12-19T01:00:00Z")
        self.assertEqual(sleep.call_count, 3)

    def test_fetch_switches_provider_without_repeating_failed_primary(self):
        error = HTTPError("https://example.test", 502, "Bad Gateway", {}, BytesIO(b"gateway timeout"))
        success = FakeResponse(json.dumps({"elements": []}).encode())
        config = dict(collector.CONFIG)
        config["overpass_endpoints"] = ["https://primary.test/api/interpreter", "https://fallback.test/api/interpreter"]
        with patch.object(collector, "CONFIG", config), \
             patch.object(collector, "query_tiles", return_value=[(53, -2, 54, -1)]), \
             patch.object(collector, "urlopen", side_effect=[error, success]) as request:
            result = collector.fetch()
        self.assertEqual(result["elements"], [])
        self.assertEqual(request.call_count, 2)

    def test_fetch_skips_endpoint_returning_osm3s_runtime_error_html(self):
        broken = FakeResponse(b"<html><body>Error: runtime error: open64 Unix_Socket</body></html>")
        success = FakeResponse(json.dumps({"elements": []}).encode())
        config = dict(collector.CONFIG)
        config["overpass_endpoints"] = ["https://broken.test/api/interpreter", "https://fallback.test/api/interpreter"]
        with patch.object(collector, "CONFIG", config), \
             patch.object(collector, "query_tiles", return_value=[(53, -2, 54, -1)]), \
             patch.object(collector, "urlopen", side_effect=[broken, success]) as request:
            result = collector.fetch()
        self.assertEqual(result["elements"], [])
        self.assertEqual(request.call_count, 2)

    def test_fetch_fails_fast_on_bad_query_response(self):
        error = HTTPError("https://example.test", 400, "Bad Request", {}, BytesIO(b"query syntax error"))
        with patch.object(collector, "query_tiles", return_value=[(53, -2, 54, -1)]), \
             patch.object(collector, "urlopen", side_effect=error) as request:
            with self.assertRaisesRegex(RuntimeError, "HTTP 400"):
                collector.fetch()
        self.assertEqual(request.call_count, 1)

    def test_normalise_and_statuses(self):
        base = {"type": "node", "id": 1, "lat": 53.5, "lon": -1.2}
        active = collector.normalise({**base, "tags": {"emergency": "fire_hydrant", "fire_hydrant:type": "pillar", "ref": "H1", "user": "private"}})
        self.assertEqual(active["status"], "active")
        self.assertEqual(active["tags"]["ref"], "H1")
        self.assertNotIn("user", active["tags"])
        legacy = collector.normalise({**base, "tags": {"amenity": "fire_hydrant"}})
        disused = collector.normalise({**base, "tags": {"disused:emergency": "fire_hydrant"}})
        self.assertEqual(legacy["status"], "legacy")
        self.assertEqual(disused["status"], "disused")

    def test_summary_and_completeness_use_active_denominator(self):
        items = [
            {"status": "active", "tags": {"emergency": "fire_hydrant", "fire_hydrant:type": "pillar", "ref": "A"}},
            {"status": "active", "tags": {"emergency": "fire_hydrant"}},
            {"status": "legacy", "tags": {"amenity": "fire_hydrant"}},
        ]
        result = collector.summarise(items)
        self.assertEqual(result["active_count"], 2)
        self.assertEqual(result["legacy_count"], 1)
        type_coverage = next(x for x in result["coverage"] if x["field"] == "type")
        self.assertEqual(type_coverage["percentage"], 50.0)
        self.assertEqual(result["breakdowns"]["type"], {"pillar": 1, "unspecified": 1})


if __name__ == "__main__":
    unittest.main()
