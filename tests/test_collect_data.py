import importlib.util
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "collect_data.py"
spec = importlib.util.spec_from_file_location("collector", SCRIPT)
collector = importlib.util.module_from_spec(spec)
spec.loader.exec_module(collector)

class CollectorTests(unittest.TestCase):
    def test_overpass_query_is_bounded_and_covers_tag_variants(self):
        query = collector.query_text()
        self.assertIn('area["ISO3166-1"="GB"]', query)
        self.assertIn("node(area.searchArea)["emergency"="fire_hydrant"]", query)
        self.assertIn("["amenity"="fire_hydrant"]", query)
        self.assertIn("["disused:emergency"="fire_hydrant"]", query)

    def test_normalise_and_statuses(self):
        base = {"type":"node","id":1,"lat":53.5,"lon":-1.2}
        active = collector.normalise({**base,"tags":{"emergency":"fire_hydrant","fire_hydrant:type":"pillar","ref":"H1","user":"private"}})
        self.assertEqual(active["status"],"active")
        self.assertEqual(active["tags"]["ref"],"H1")
        self.assertNotIn("user",active["tags"])
        legacy = collector.normalise({**base,"tags":{"amenity":"fire_hydrant"}})
        disused = collector.normalise({**base,"tags":{"disused:emergency":"fire_hydrant"}})
        self.assertEqual(legacy["status"],"legacy")
        self.assertEqual(disused["status"],"disused")

    def test_summary_and_completeness_use_active_denominator(self):
        items = [
            {"status":"active","tags":{"emergency":"fire_hydrant","fire_hydrant:type":"pillar","ref":"A"}},
            {"status":"active","tags":{"emergency":"fire_hydrant"}},
            {"status":"legacy","tags":{"amenity":"fire_hydrant"}},
        ]
        result = collector.summarise(items)
        self.assertEqual(result["active_count"],2)
        self.assertEqual(result["legacy_count"],1)
        type_coverage = next(x for x in result["coverage"] if x["field"]=="type")
        self.assertEqual(type_coverage["percentage"],50.0)
        self.assertEqual(result["breakdowns"]["type"],{"pillar":1,"unspecified":1})

if __name__ == "__main__":
    unittest.main()
