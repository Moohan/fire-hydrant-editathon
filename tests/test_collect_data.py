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
    def test_overpass_query_uses_compact_bounded_query_and_supported_filters(self):
        query = collector.query_text()
        self.assertIn('area["ISO3166-1"="GB"]', query)
        self.assertEqual(query.count("nwr(area.searchArea)"), 3)
        for key in ("emergency", "amenity", "disused:emergency"):
            self.assertIn(f'nwr(area.searchArea)["{key}"="fire_hydrant"];', query)
        self.assertIn("out center;", query)
        self.assertNotIn("out meta", query)

    def test_fetch_retries_502_and_accepts_json_from_fallback(self):
        error = HTTPError("https://example.test", 502, "Bad Gateway", {}, BytesIO(b"queue full"))
        response = FakeResponse(json.dumps({"elements": []}).encode())
        with patch.object(collector, "urlopen", side_effect=[error, response]) as request, \
             patch.object(collector.time, "sleep") as sleep:
            result = collector.fetch()
        self.assertEqual(result, {"elements": []})
        self.assertEqual(request.call_count, 2)
        sleep.assert_not_called()

    def test_fetch_retries_empty_non_json_response(self):
        empty = FakeResponse(b"")
        response = FakeResponse(json.dumps({"elements": []}).encode())
        with patch.object(collector, "urlopen", side_effect=[empty, response]) as request, \
             patch.object(collector.time, "sleep") as sleep:
            result = collector.fetch()
        self.assertEqual(result, {"elements": []})
        self.assertEqual(request.call_count, 2)
        sleep.assert_not_called()

    def test_fetch_fails_fast_on_non_retryable_query_error_and_shows_body(self):
        error = HTTPError("https://example.test", 400, "Bad Request", {}, BytesIO(b"query syntax error"))
        with patch.object(collector, "urlopen", side_effect=error) as request:
            with self.assertRaisesRegex(RuntimeError, "query syntax error"):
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
