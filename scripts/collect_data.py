#!/usr/bin/env python3
"""Collect one ONS ITL1 fire-hydrant region per run."""
import argparse,json,time
from collections import Counter
from datetime import datetime,timezone
from pathlib import Path
from urllib.error import HTTPError,URLError
from urllib.parse import urlencode
from urllib.request import Request,urlopen
ROOT=Path(__file__).resolve().parents[1];CONFIG=json.loads((ROOT/"config.json").read_text())
DATA=ROOT/"site"/"data";REGION_DATA=DATA/"regions";BOUNDARIES=REGION_DATA/"boundaries.geojson";STATE=REGION_DATA/"state.json"
UA="FireHydrantEditathonDashboard/2.0 (https://github.com/Moohan/fire-hydrant-editathon)"
FIELDS={"type":["fire_hydrant:type","fire_hydrant"],"position":["fire_hydrant:position"],"water_source":["water_source","fire_hydrant:water_source"],"pressure":["fire_hydrant:pressure"],"diameter":["fire_hydrant:diameter"],"flow_capacity":["fire_hydrant:flow_capacity"],"ref":["ref"],"manufacturer":["manufacturer"],"access":["access"]}
TAG_KEYS=set(sum(FIELDS.values(),[]))|{"emergency","amenity","disused:emergency"}
class EndpointUnavailable(RuntimeError): pass
def now(): return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00","Z")
def paths(r):
 p=REGION_DATA/r["slug"];return p/"snapshot.json",p/"history.json"
def initialise():
 REGION_DATA.mkdir(parents=True,exist_ok=True)
 for r in CONFIG["regions"]:
  s,h=paths(r);s.parent.mkdir(parents=True,exist_ok=True)
  if not s.exists(): s.write_text(json.dumps({"schema_version":1,"status":"awaiting_first_refresh","region":{"name":r["name"],"code":r["code"]},"generated_at":None,"osm_data_timestamp":None,"summary":None,"elements":[]},indent=2)+"\n")
  if not h.exists(): h.write_text('{"schema_version":1,"records":[]}\n')
 if not STATE.exists(): STATE.write_text('{"schema_version":1,"regions":{}}\n')
def state_read():
 try: x=json.loads(STATE.read_text())
 except (OSError,json.JSONDecodeError): x={"regions":{}}
 x.setdefault("regions",{});return x
def choose(state):
 a=state.get("regions",{})
 return min(enumerate(CONFIG["regions"]),key=lambda p:(a.get(p[1]["slug"],{}).get("last_attempted_at",""),p[0]))[1]
def get(url,timeout=90):
 with urlopen(Request(url,headers={"User-Agent":UA}),timeout=timeout) as r:return r.read()
def boundaries():
 if BOUNDARIES.exists(): data=json.loads(BOUNDARIES.read_text())
 else:
  data=json.loads(get(CONFIG["boundary_url"]).decode())
  if data.get("type")!="FeatureCollection": raise RuntimeError("ONS boundary response was not GeoJSON")
  BOUNDARIES.write_text(json.dumps(data,separators=(",",":"))+"\n")
 found={}
 for f in data.get("features",[]):
  p=f.get("properties") or {};code=p.get("ITL125CD") or p.get("itl125cd")
  if code:found[code]=f.get("geometry")
 missing=[r["code"] for r in CONFIG["regions"] if r["code"] not in found]
 if missing:raise RuntimeError("ONS boundary codes missing: "+", ".join(missing))
 return found
def polygons(g):
 t=g.get("type");c=g.get("coordinates",[])
 if t=="Polygon":return [c]
 if t=="MultiPolygon":return c
 if t=="GeometryCollection":return [p for x in g.get("geometries",[]) for p in polygons(x)]
 raise ValueError("Unsupported boundary geometry "+str(t))
def coords(v):
 if isinstance(v,list) and len(v)>=2 and all(isinstance(x,(int,float)) for x in v[:2]):yield v
 elif isinstance(v,list):
  for x in v:yield from coords(x)
def bounds(g):
 p=list(coords(g.get("coordinates",[])))
 if not p:p=[x for z in g.get("geometries",[]) for x in coords(z.get("coordinates",[]))]
 if not p:raise ValueError("Empty region boundary")
 return min(x[1] for x in p),min(x[0] for x in p),max(x[1] for x in p),max(x[0] for x in p)
def in_ring(lon,lat,ring):
 inside=False
 for i,p in enumerate(ring):
  x1,y1=p[:2];x2,y2=ring[(i+1)%len(ring)][:2]
  if (y1>lat)!=(y2>lat) and lon<(x2-x1)*(lat-y1)/(y2-y1)+x1:inside=not inside
 return inside
def contains(lon,lat,g):
 for p in polygons(g):
  if p and in_ring(lon,lat,p[0]) and not any(in_ring(lon,lat,h) for h in p[1:]):return True
 return False
def tiles(g):
 s,w,n,e=bounds(g);size=float(CONFIG.get("tile_size_degrees",3));over=float(CONFIG.get("query_overlap_degrees",.02))
 if size<=0 or over<0:raise ValueError("Invalid tile size/overlap")
 out=[];y=s
 while y<n:
  top=min(y+size,n);x=w
  while x<e:
   right=min(x+size,e);out.append((max(-90,y-(over if y>s else 0)),max(-180,x-(over if x>w else 0)),min(90,top+(over if top<n else 0)),min(180,right+(over if right<e else 0))));x=right
  y=top
 return out
def query(b):
 s,w,n,e=b;bb=f"({s:.6f},{w:.6f},{n:.6f},{e:.6f})";t=int(CONFIG.get("overpass_timeout_seconds",120))
 return f'[out:json][timeout:{t}];(nwr{bb}["emergency"="fire_hydrant"];nwr{bb}["amenity"="fire_hydrant"];nwr{bb}["disused:emergency"="fire_hydrant"];);out center;'
def overpass(endpoint,b):
 body=urlencode({"data":query(b)}).encode();req=Request(endpoint,data=body,headers={"Content-Type":"application/x-www-form-urlencoded","User-Agent":UA})
 try:
  with urlopen(req,timeout=int(CONFIG.get("overpass_timeout_seconds",120))+30) as r:raw=r.read()
 except HTTPError as e:
  detail=e.read().decode("utf-8",errors="replace")[:1000]
  if e.code==400:raise RuntimeError("Overpass query rejected: "+detail) from e
  raise EndpointUnavailable(f"{endpoint}: HTTP {e.code} {detail}") from e
 except (URLError,TimeoutError) as e:raise EndpointUnavailable(f"{endpoint}: {e}") from e
 try:d=json.loads(raw.decode())
 except (UnicodeDecodeError,json.JSONDecodeError) as e:raise EndpointUnavailable(f"{endpoint}: invalid JSON {raw[:300]!r}") from e
 if not isinstance(d,dict) or not isinstance(d.get("elements"),list) or d.get("remark"):raise EndpointUnavailable(f"{endpoint}: "+str(d.get("remark","invalid response")))
 return d
def fetch(g):
 ts=tiles(g);errors=[];pause=float(CONFIG.get("query_pause_seconds",1))
 for endpoint in CONFIG["overpass_endpoints"]:
  objects={};stamps=[]
  try:
   for i,b in enumerate(ts,1):
    d=overpass(endpoint,b)
    for x in d["elements"]:
     k=(x.get("type"),x.get("id"))
     if None not in k:objects.setdefault(k,x)
    stamp=(d.get("osm3s") or {}).get("timestamp_osm_base")
    if stamp:stamps.append(stamp)
    print(f"Tile {i}/{len(ts)} from {endpoint}: {len(d['elements'])} objects",flush=True)
    if i<len(ts) and pause:time.sleep(pause)
  except EndpointUnavailable as e:
   errors.append(str(e));print("Discarding partial provider results: "+str(e),flush=True);continue
  return {"elements":list(objects.values()),"osm3s":{"timestamp_osm_base":min(stamps) if stamps else None}}
 raise RuntimeError("All providers failed: "+"; ".join(errors))
def normalise(x):
 t={k:v for k,v in (x.get("tags") or {}).items() if k in TAG_KEYS}
 if x.get("lat") is not None:lat,lon=x["lat"],x["lon"]
 elif x.get("center"):lat,lon=x["center"]["lat"],x["center"]["lon"]
 else:return None
 if t.get("emergency")=="fire_hydrant":status="active"
 elif t.get("disused:emergency")=="fire_hydrant":status="disused"
 elif t.get("amenity")=="fire_hydrant":status="legacy"
 else:return None
 return {"type":x["type"],"id":x["id"],"lat":lat,"lon":lon,"status":status,"tags":t}
def summary(items):
 active=[x for x in items if x["status"]=="active"];types=Counter(next((x["tags"][k] for k in FIELDS["type"] if x["tags"].get(k)),"unspecified") for x in active);coverage=[]
 for f,keys in FIELDS.items():
  n=sum(any(x["tags"].get(k) for k in keys) for x in active);coverage.append({"field":f,"label":f.replace("_"," ").title(),"count":n,"percentage":round(n*100/len(active),1) if active else 0})
 return {"active_count":len(active),"legacy_count":sum(x["status"]=="legacy" for x in items),"disused_count":sum(x["status"]=="disused" for x in items),"breakdowns":{"type":dict(types)},"coverage":coverage}
def save(r,raw,items,stamp):
 sp,hp=paths(r)
 if len(items)<int(CONFIG.get("minimum_expected_elements",1)):raise RuntimeError("Regional result below safety threshold; old snapshot retained")
 items.sort(key=lambda x:(x["type"],x["id"]));sm=summary(items);old=json.loads(sp.read_text());hist=json.loads(hp.read_text())
 oldids={f'{x["type"]}/{x["id"]}' for x in old.get("elements",[]) if x.get("status")=="active"};newids={f'{x["type"]}/{x["id"]}' for x in items if x.get("status")=="active"};base=not bool(old.get("generated_at"))
 rec={"date":stamp[:10],"active_count":sm["active_count"],"legacy_count":sm["legacy_count"],"disused_count":sm["disused_count"],"added_to_active_set":None if base else len(newids-oldids),"removed_from_active_set":None if base else len(oldids-newids),"is_baseline":base}
 records=hist.get("records",[])
 if records and records[-1].get("date")==rec["date"]:records[-1]=rec
 else:records.append(rec)
 sp.write_text(json.dumps({"schema_version":1,"status":"ready","region":{"name":r["name"],"code":r["code"]},"generated_at":stamp,"osm_data_timestamp":raw.get("osm3s",{}).get("timestamp_osm_base"),"summary":sm,"elements":items},separators=(",",":"))+"\n")
 hp.write_text(json.dumps({"schema_version":1,"baseline_date":next((x["date"] for x in records if x.get("is_baseline")),None),"baseline_active_count":next((x["active_count"] for x in records if x.get("is_baseline")),None),"records":records},indent=2)+"\n")
def collect(r):
 initialise();state=state_read();entry=state["regions"].setdefault(r["slug"],{});entry.update({"last_attempted_at":now(),"status":"running","error":None});STATE.write_text(json.dumps(state,indent=2)+"\n")
 try:
  g=boundaries()[r["code"]];raw=fetch(g);items=[]
  for x in raw["elements"]:
   e=normalise(x)
   if e and contains(e["lon"],e["lat"],g):items.append(e)
  save(r,raw,items,now());entry.update({"status":"success","last_successful_at":now(),"error":None});print(f"Saved {r['name']}: {len(items)} objects.")
 except Exception as e:entry.update({"status":"failed","error":str(e)[:1000]});print(f"Refresh failed for {r['name']}; retaining previous data: {e}",flush=True)
 STATE.write_text(json.dumps(state,indent=2)+"\n")
def main():
 p=argparse.ArgumentParser(description=__doc__);p.add_argument("--region");a=p.parse_args();initialise()
 r=next((x for x in CONFIG["regions"] if x["slug"]==a.region),None) if a.region else choose(state_read())
 if r is None:p.error("Unknown region slug: "+str(a.region))
 print("Refreshing "+r["name"]);collect(r)
if __name__=="__main__":main()
