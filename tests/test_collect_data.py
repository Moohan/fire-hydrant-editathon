import importlib.util,json,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from io import BytesIO
spec=importlib.util.spec_from_file_location("collector",Path(__file__).resolve().parents[1]/"scripts"/"collect_data.py")
c=importlib.util.module_from_spec(spec);spec.loader.exec_module(c)
class Response:
 def __init__(self,b):self.b=b
 def __enter__(self):return self
 def __exit__(self,*a):return False
 def read(self):return self.b
class Tests(unittest.TestCase):
 def test_twelve_regions(self):
  self.assertEqual(len(c.CONFIG["regions"]),12);self.assertEqual(c.CONFIG["regions"][2]["code"],"TLE")
 def test_polygon_hole(self):
  g={"type":"Polygon","coordinates":[[[-2,50],[2,50],[2,54],[-2,54],[-2,50]],[[-1,51],[1,51],[1,53],[-1,53],[-1,51]]]}
  self.assertEqual(c.bounds(g),(50,-2,54,2));self.assertTrue(c.contains(-1.5,52,g));self.assertFalse(c.contains(0,52,g))
 def test_tiles(self):
  g={"type":"Polygon","coordinates":[[[-4,50],[2,50],[2,56],[-4,56],[-4,50]]]}
  t=c.tiles(g);self.assertGreater(len(t),1);self.assertEqual((min(x[0] for x in t),max(x[2] for x in t),min(x[1] for x in t),max(x[3] for x in t)),(50,56,-4,2))
 def test_query(self):
  q=c.query((53,-2,54,-1))
  for k in ("emergency","amenity","disused:emergency"):self.assertIn(f'["{k}"="fire_hydrant"]',q)
  self.assertIn("out center",q);self.assertNotIn("out meta",q)
 def test_oldest_region(self):
  s={"regions":{r["slug"]:{"last_attempted_at":"2026-12-19T09:00:00Z"} for r in c.CONFIG["regions"]}}
  s["regions"]["north-west"]["last_attempted_at"]="2026-12-18T09:00:00Z"
  self.assertEqual(c.choose(s)["slug"],"north-west")
 def test_allowlist(self):
  x=c.normalise({"type":"node","id":1,"lat":53,"lon":-1,"tags":{"emergency":"fire_hydrant","user":"private"}})
  self.assertEqual(x["status"],"active");self.assertNotIn("user",x["tags"])
 def test_statuses(self):
  base={"type":"node","id":1,"lat":53,"lon":-1}
  self.assertEqual(c.normalise({**base,"tags":{"amenity":"fire_hydrant"}})["status"],"legacy")
  self.assertEqual(c.normalise({**base,"tags":{"disused:emergency":"fire_hydrant"}})["status"],"disused")
 def test_fallback_discards_partial_results(self):
  err=HTTPError("https://one",504,"Timeout",{},BytesIO(b"timeout"));ok=Response(b'{"elements":[]}')
  cfg=dict(c.CONFIG);cfg["overpass_endpoints"]=["https://one","https://two"]
  g={"type":"Polygon","coordinates":[[[-2,50],[2,50],[2,54],[-2,54],[-2,50]]]}
  with patch.object(c,"CONFIG",cfg),patch.object(c,"tiles",return_value=[(50,-2,52,0),(52,0,54,2)]),patch.object(c,"urlopen",side_effect=[Response(b'{"elements":[{"type":"node","id":1}]}'),err,ok,ok]),patch.object(c.time,"sleep"):
   result=c.fetch(g)
  self.assertEqual(result["elements"],[])
 def test_independent_baseline(self):
  r={"slug":"test","name":"Test","code":"TST"}
  with tempfile.TemporaryDirectory() as d:
   old=c.REGION_DATA;c.REGION_DATA=Path(d)
   try:
    sp,hp=c.paths(r);sp.parent.mkdir(parents=True);sp.write_text('{"generated_at":null,"elements":[]}');hp.write_text('{"records":[]}')
    c.save(r,{"osm3s":{}},[{"type":"node","id":1,"lat":53,"lon":-1,"status":"active","tags":{"emergency":"fire_hydrant"}}],"2026-12-19T12:00:00Z")
    self.assertTrue(json.loads(hp.read_text())["records"][0]["is_baseline"])
   finally:c.REGION_DATA=old
if __name__=="__main__":unittest.main()
