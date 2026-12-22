"use strict";
const fmt=value=>Number(value||0).toLocaleString("en-GB");
const pct=value=>Number(value||0).toFixed(1)+"%";
const ROWS_PAGE_SIZE=250;
const byId=id=>document.getElementById(id);
const STANDARD_TYPES=new Set(["underground","pillar","wall","pipe"]);
const STANDARD_POSITIONS=new Set(["green","sidewalk","lane","parking_lot"]);
const UNCERTAIN_DIAMETER_MARKERS=["prob","unknown","nn","fixme","?",";"];
const POSITION_LABELS={sidewalk:"Pavement",lane:"Roadside",green:"Verge / green space",parking_lot:"Parking area"};
const ISSUE_LABELS={
  missing_coordinates:"Missing GPS position",
  missing_position:"Missing physical position",
  missing_diameter:"Missing main diameter",
  diameter_unreadable:"No diameter marked on plate",
  nonstandard_type:"Unusual hydrant type",
  nonstandard_position:"Unusual physical position",
  ambiguous_diameter:"Unclear diameter units or value",
  possible_inch_value:"Check possible old-inch value",
  missing_type:"Missing hydrant type",
  co_located:"Same coordinates as another object"
};
const ISSUE_NOTES={
  missing_coordinates:"The object has no usable GPS coordinates. Locate the actual cover before moving or adding the point.",
  missing_position:"The hydrant's pavement, roadside, verge or parking position is not recorded.",
  missing_diameter:"No main diameter is recorded. Check a legible hydrant marker or reliable source.",
  diameter_unreadable:"No signed diameter is recorded. The sign may be missing, damaged or unreadable; do not infer a diameter.",
  nonstandard_type:"The value is outside the commonly documented type values; it may still have local meaning.",
  nonstandard_position:"The value is outside the documented physical-position values. Check for a typo or descriptive note.",
  ambiguous_diameter:"The diameter value or its units are unclear. Verify the original sign before using it.",
  possible_inch_value:"This bare number is interpreted as millimetres by OSM, but a small value may have come from an older inch-marked sign. Check the original plate before editing.",
  missing_type:"No hydrant type is recorded. Add one only when it can be established.",
  co_located:"Another mapped hydrant has exactly the same coordinates. Check whether both objects represent separate features."
};
let overview=null;
let latestScopeRequest=0;
let regionSnapshots={};
let subregionSnapshots={};
let subregions=[];
let currentElements=[];
let currentHistory=[];
let map=null;
let charts={};
let coLocatedKeys=new Set();
let currentLocation=null;
let visibleRows=ROWS_PAGE_SIZE;
let activeScope=null;

async function json(path){
  const response=await fetch(path,{cache:"no-store"});
  if(!response.ok){
    const error=new Error("Could not load "+path+" ("+response.status+")");
    error.status=response.status;
    error.path=path;
    throw error;
  }
  return response.json();
}
function escapeHtml(value){
  return String(value??"").replace(/[&<>"']/g,char=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[char]));
}
function setChart(id,config){
  if(charts[id])charts[id].destroy();
  charts[id]=new Chart(byId(id),config);
}
function fieldCount(summary,field){
  return (summary.coverage||[]).find(item=>item.field===field)?.count||0;
}
function fieldPercentage(summary,field){
  return (summary.coverage||[]).find(item=>item.field===field)?.percentage||0;
}
function parseDiameter(value){
  const raw=String(value??"").trim();
  if(!raw||UNCERTAIN_DIAMETER_MARKERS.some(marker=>raw.toLowerCase().includes(marker)))return null;
  const match=raw.match(/^(\d+(?:[.,]\d+)?)\s*(mm|millimetres?|millimeters?|in|inch(?:es)?|"|″|'')?$/i);
  if(!match)return null;
  const amount=Number(match[1].replace(",","."));
  const unit=(match[2]||"mm").toLowerCase();
  const inches=["in","inch","inches",'"',"″","''"].includes(unit);
  return {raw,amount,unit:inches?"in":"mm",hasUnit:Boolean(match[2]),mm:inches?amount*25.4:amount};
}
function possibleInchValue(value){
  const raw=String(value??"").trim();
  const normalised=raw.replace(",",".");
  if(!/^\d+(?:\.\d+)?$/.test(normalised))return false;
  const amount=Number(normalised);
  return amount>=1&&amount<=12;
}
function diameterDisplay(tags){
  const raw=tags["fire_hydrant:diameter"];
  if(!raw)return tags["fire_hydrant:diameter:signed"]==="no"?"No diameter recorded on marker":"Not recorded";
  const parsed=parseDiameter(raw);
  if(!parsed)return "Check value: "+raw;
  if(parsed.unit==="in")return raw+" (≈"+Number(parsed.mm.toFixed(1))+" mm)";
  const mm=parsed.mm;
  const cm=mm/10;
  const display=String(mm).replace(/\.0$/,"")+" mm ("+Number(cm.toFixed(1))+" cm)";
  return !parsed.hasUnit&&possibleInchValue(raw)?display+" · check possible old-inch value":display;
}
function positionDisplay(value){
  if(!value)return "Not recorded";
  return Object.prototype.hasOwnProperty.call(POSITION_LABELS,value)?POSITION_LABELS[value]:value+" (check tag)";
}
function hasCoordinates(element){
  return typeof element.lat==="number"&&Number.isFinite(element.lat)&&element.lat>=-90&&element.lat<=90&&
    typeof element.lon==="number"&&Number.isFinite(element.lon)&&element.lon>=-180&&element.lon<=180;
}
function coordinateDisplay(element){
  return hasCoordinates(element)?element.lat.toFixed(6)+", "+element.lon.toFixed(6):"Not recorded";
}
function distanceMetres(element){
  if(!currentLocation||!hasCoordinates(element))return Infinity;
  const radians=degrees=>degrees*Math.PI/180;
  const lat1=radians(currentLocation.latitude);
  const lat2=radians(element.lat);
  const deltaLat=lat2-lat1;
  const deltaLon=radians(element.lon-currentLocation.longitude);
  const a=Math.sin(deltaLat/2)**2+
    Math.cos(lat1)*Math.cos(lat2)*Math.sin(deltaLon/2)**2;
  const boundedA=Math.min(1,Math.max(0,a));
  return 6371008.8*2*Math.atan2(Math.sqrt(boundedA),Math.sqrt(1-boundedA));
}
function distanceDisplay(element){
  const distance=distanceMetres(element);
  if(!Number.isFinite(distance))return "—";
  if(distance<1000)return Math.round(distance/10)*10+" m";
  return (distance/1000).toFixed(1)+" km";
}
function requestCurrentLocation(){
  const button=byId("nearest-location");
  const status=byId("location-status");
  if(!navigator.geolocation){
    status.textContent="This browser does not support location access.";
    return;
  }
  button.disabled=true;
  button.textContent="Getting location…";
  status.textContent="Requesting your location from the browser…";
  navigator.geolocation.getCurrentPosition(position=>{
    currentLocation={
      latitude:position.coords.latitude,
      longitude:position.coords.longitude
    };
    button.disabled=false;
    button.textContent="Clear distance sort";
    status.textContent="Sorted by straight-line distance within this region. Your location stays in this browser and is not sent to the project.";
    renderRows();
  },error=>{
    button.disabled=false;
    button.textContent="Sort nearest to me";
    if(error.code===1){
      status.textContent="Location permission was denied. Allow location access in your browser settings and try again.";
    }else if(error.code===2){
      status.textContent="Your current location is unavailable. Check your device location settings and try again.";
    }else if(error.code===3){
      status.textContent="The location request timed out. Try again.";
    }else{
      status.textContent="The browser could not get your location. Try again.";
    }
  },{enableHighAccuracy:false,timeout:15000,maximumAge:30000});
}
function toggleLocationSort(){
  if(currentLocation){
    currentLocation=null;
    byId("nearest-location").textContent="Sort nearest to me";
    byId("location-status").textContent="Distance sorting cleared. Your location has been removed from this page's memory.";
    renderRows();
    return;
  }
  requestCurrentLocation();
}
function qualityFlags(element){
  if(element.status!=="active")return [];
  const tags=element.tags||{};
  const type=tags["fire_hydrant:type"]||tags.fire_hydrant||"";
  const position=tags["fire_hydrant:position"]||"";
  const diameter=String(tags["fire_hydrant:diameter"]||"").trim();
  const signed=tags["fire_hydrant:diameter:signed"];
  const flags=[];
  if(!hasCoordinates(element))flags.push("missing_coordinates");
  if(!type)flags.push("missing_type");
  else if(!STANDARD_TYPES.has(type))flags.push("nonstandard_type");
  if(!position)flags.push("missing_position");
  else if(!STANDARD_POSITIONS.has(position))flags.push("nonstandard_position");
  if(signed==="no")flags.push("diameter_unreadable");
  else if(!diameter)flags.push("missing_diameter");
  else if(!parseDiameter(diameter))flags.push("ambiguous_diameter");
  else if(possibleInchValue(diameter)&&!/[a-zA-Z"″']/.test(diameter))flags.push("possible_inch_value");
  if(coLocatedKeys.has(objectKey(element)))flags.push("co_located");
  return flags;
}
function objectKey(element){return element.type+"/"+element.id;}
function prepareCoLocated(elements){
  const locations=new Map();
  elements.forEach(element=>{
    if(element.status!=="active"||element.lat===null||element.lon===null||element.lat===undefined||element.lon===undefined)return;
    const key=String(element.lat)+","+String(element.lon);
    if(!locations.has(key))locations.set(key,[]);
    locations.get(key).push(objectKey(element));
  });
  coLocatedKeys=new Set([...locations.values()].filter(group=>group.length>1).flat());
}
function qualitySummary(elements){
  prepareCoLocated(elements);
  const totals={missing_coordinates_count:0,missing_type_count:0,missing_position_count:0,missing_diameter_count:0,diameter_unreadable_count:0,nonstandard_type_count:0,nonstandard_position_count:0,ambiguous_diameter_count:0,co_located_group_count:0,possible_inch_value_count:0,co_located_object_count:coLocatedKeys.size};
  const groups=new Set();
  elements.forEach(element=>{
    qualityFlags(element).forEach(flag=>{
      if(flag==="co_located"){
        groups.add(String(element.lat)+","+String(element.lon));
      }else{
        const key=flag+"_count";
        totals[key]=(totals[key]||0)+1;
      }
    });
  });
  totals.co_located_group_count=groups.size;
  return totals;
}
function flaggedObjectCount(elements){
  return elements.filter(element=>qualityFlags(element).length>0).length;
}
function aggregateQuality(regions){
  const totals={missing_coordinates_count:0,missing_type_count:0,missing_position_count:0,missing_diameter_count:0,diameter_unreadable_count:0,nonstandard_type_count:0,nonstandard_position_count:0,ambiguous_diameter_count:0,possible_inch_value_count:0,co_located_group_count:0,co_located_object_count:0};
  regions.forEach(region=>{
    const quality=region.summary?.quality||{};
    Object.keys(totals).forEach(key=>totals[key]+=Number(quality[key]||0));
  });
  return totals;
}
function setStat(index,label,value,note){
  byId("stat-"+index+"-label").textContent=label;
  byId("stat-"+index).textContent=value;
  byId("stat-"+index+"-note").textContent=note;
}
function setOverviewStats(){
  const summary=overview.summary;
  setStat("one","Mapped active hydrants",fmt(summary.active_count||0),"Objects tagged emergency=fire_hydrant");
  setStat("two","Regions with snapshots",fmt(overview.ready_region_count||0)+" / "+fmt(overview.region_count||0),"Latest successful regional snapshots");
  setStat("three","Ground position recorded",pct(fieldPercentage(summary,"position")),"Pavement, roadside, verge or parking area");
  setStat("four","Main diameter recorded",pct(fieldPercentage(summary,"diameter")),"Nominal water-main diameter");
}
function setRegionStats(snapshot,quality){
  const summary=snapshot.summary||{};
  const active=Number(summary.active_count||0);
  const coordinates=active-Number(quality.missing_coordinates_count||0);
  const positionCount=fieldCount(summary,"position");
  const diameterCount=fieldCount(summary,"diameter");
  setStat("one","Mapped active hydrants",snapshot.generated_at?fmt(active):"—",snapshot.generated_at?"Current regional snapshot":"No successful collection yet");
  setStat("two","Valid coordinates present",snapshot.generated_at&&active?pct(coordinates/active*100):"—",
    active?fmt(coordinates)+" of "+fmt(active)+" have valid coordinates; cover-position accuracy is not verified.":"No active mapped hydrants");
  setStat("three","Physical position recorded",snapshot.generated_at&&active?pct(positionCount/active*100):"—",
    active?"Pavement, roadside, verge or parking area":"No active mapped hydrants");
  setStat("four","Main diameter recorded",snapshot.generated_at&&active?pct(diameterCount/active*100):"—",
    active?"Nominal water-main diameter":"No active mapped hydrants");
}
function renderOpportunityCards(quality,regions){
  const definitions=[
    ["missing_coordinates_count","Missing GPS","Hydrant node has no valid coordinates","missing_coordinates"],
    ["missing_type_count","Missing hydrant type","No hydrant type is recorded","missing_type"],
    ["nonstandard_type_count","Unusual hydrant type","Check values outside commonly documented types","nonstandard_type"],
    ["nonstandard_position_count","Unusual physical position","Check values outside documented physical positions","nonstandard_position"],
    ["missing_position_count","Missing physical position","Pavement, roadside, verge or parking area not recorded","missing_position"],
    ["missing_diameter_count","Missing main diameter","No readable main diameter recorded","missing_diameter"],
    ["diameter_unreadable_count","No diameter shown","Marker is recorded with no signed diameter","diameter_unreadable"],
    ["ambiguous_diameter_count","Unclear diameter","Check units or non-numeric value before using","ambiguous_diameter"],
    ["possible_inch_value_count","Possible old-inch value","Small bare values default to mm; check original plate","possible_inch_value"],
    ["co_located_group_count","Co-located groups","Locations with multiple mapped objects","co_located"]
  ];
  byId("opportunity-cards").innerHTML=definitions.map(([key,label,note,issue])=>{
    const count=Number(quality[key]||0);
    return '<button class="opportunity-card" type="button" data-issue="'+issue+'" '+(count?"":"disabled")+"><strong>"+fmt(count)+"</strong><span>"+label+"</span></button>";
  }).join("");
  byId("opportunity-cards").querySelectorAll("button[data-issue]").forEach(button=>{
    button.addEventListener("click",()=>openOpportunity(button.dataset.issue,regions));
  });
}
function renderRegionRows(){
  const sort=byId("region-sort").value;
  const rows=[...overview.regions];
  const missing=(region,key)=>Number(region.summary?.quality?.[key]||0);
  rows.sort((a,b)=>{
    if(sort==="name")return a.name.localeCompare(b.name);
    if(sort==="coordinates")return missing(b,"missing_coordinates_count")-missing(a,"missing_coordinates_count");
    if(sort==="position")return missing(b,"missing_position_count")-missing(a,"missing_position_count");
    if(sort==="diameter")return missing(b,"missing_diameter_count")-missing(a,"missing_diameter_count");
    if(sort==="quality")return totalReviewPrompts(b)-totalReviewPrompts(a);
    return (b.summary?.active_count||0)-(a.summary?.active_count||0);
  });
  byId("region-rows").innerHTML=rows.map(region=>{
    const summary=region.summary||{};
    const q=summary.quality||{};
    const ageHours=region.generated_at?(Date.now()-new Date(region.generated_at).getTime())/3600000:Infinity;
    const stale=region.status==="ready"&&ageHours>36;
    const status=region.refresh_status==="failed"?"Last attempt failed":stale?"Snapshot is stale":region.refresh_status==="success"?"Successful":region.status==="ready"?"Snapshot available":"Awaiting first collection";
    const statusClass=region.refresh_status==="failed"?"failed":stale?"stale":region.status==="ready"?"":"waiting";
    const refreshed=region.generated_at?formatDate(region.generated_at):"—";
    const detail=region.refresh_status==="failed"&&region.last_error?" title='"+escapeHtml(region.last_error)+"'":"";
    const active=Number(summary.active_count||0);
    const gpsPct=active?(active-Number(q.missing_coordinates_count||0))/active*100:0;
    return "<tr><td><button class='region-open' type='button' data-region='"+escapeHtml(region.slug)+"'>"+escapeHtml(region.name)+"</button></td>"+
      "<td>"+fmt(active)+"</td><td>"+(active?pct(fieldPercentage(summary,"position")):"—")+"</td>"+
      "<td>"+(active?pct(fieldPercentage(summary,"diameter")):"—")+"</td><td>"+fmt(totalReviewPrompts(region))+"</td>"+
      "<td><span title='"+escapeHtml(refreshed)+"'>"+(statusClass==="failed"?"Refresh failed":stale?"Stale":status)+"</span></td></tr>";
  }).join("");
  byId("region-rows").querySelectorAll("button[data-region]").forEach(button=>button.addEventListener("click",()=>selectRegion(button.dataset.region)));
}
function totalReviewPrompts(region){
  const q=region.summary?.quality||{};
  return ["missing_coordinates_count","missing_type_count","nonstandard_type_count","missing_position_count","missing_diameter_count","diameter_unreadable_count","ambiguous_diameter_count","possible_inch_value_count","nonstandard_position_count","co_located_object_count"].reduce((sum,key)=>sum+Number(q[key]||0),0);
}
function formatBaselineChange(value,historyPoints){
  if(historyPoints<2||value===null||value===undefined)return "Baseline";
  const amount=Number(value);
  return (amount>0?"+":"")+fmt(amount);
}
function formatDate(value){
  return new Date(value).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short"});
}
function showView(view){
  byId("explore-view").hidden=view!=="explore";
  byId("progress-view").hidden=view!=="progress";
  byId("nav-explore").setAttribute("aria-pressed",String(view==="explore"));
  byId("nav-progress").setAttribute("aria-pressed",String(view==="progress"));
}
function showExplore(){
  showView("explore");
  byId("explore-landing").hidden=Boolean(activeScope);
  byId("region-detail").hidden=!activeScope;
}
function showProgress(){
  if(activeScope&&byId("region").value!=="uk"){
    showView("progress");
    byId("uk-overview").hidden=true;
    byId("region-progress").hidden=false;
    byId("progress-title").textContent=activeScope.name;
  }else{
    renderOverview();
  }
}
function renderRegionPicker(){
  byId("region-picker").innerHTML=overview.regions.map(region=>{
    const ready=region.status==="ready"&&Boolean(region.generated_at);
    const count=ready?fmt(region.summary?.active_count||0)+" active hydrants":"Awaiting first collection";
    const status=region.refresh_status==="failed"?"Last refresh failed":ready?"Data available":"Not yet collected";
    return "<button class='region-card' type='button' data-region='"+escapeHtml(region.slug)+"' "+(ready?"":"disabled")+">"+
      "<span class='region-card-name'>"+escapeHtml(region.name)+"</span>"+
      "<strong>"+count+"</strong><small>"+status+"</small></button>";
  }).join("");
  byId("region-picker").querySelectorAll("button[data-region]").forEach(button=>
    button.addEventListener("click",()=>selectRegion(button.dataset.region))
  );
}
function renderOverview(){
  latestScopeRequest+=1;
  showView("progress");
  byId("uk-overview").hidden=false;
  byId("region-progress").hidden=true;
  byId("region").value="uk";
  byId("progress-title").textContent="United Kingdom";
  setOverviewStats();
  const quality=aggregateQuality(overview.regions);
  byId("coverage-status").textContent=overview.ready_region_count+" of "+overview.region_count+" regions have successful snapshots. Counts describe mapped OSM data, not real-world coverage.";
  byId("updated").textContent="Overview built "+formatDate(overview.generated_at)+".";
  renderOpportunityCards(quality,overview.regions);
  renderRegionRows();
  const ordered=[...overview.regions].sort((a,b)=>(b.summary?.active_count||0)-(a.summary?.active_count||0));
  setChart("regions",{
    type:"bar",
    data:{labels:ordered.map(region=>region.name),datasets:[{label:"Mapped active hydrants",data:ordered.map(region=>region.summary?.active_count||0),backgroundColor:"#287a70",borderRadius:4,maxBarThickness:25}]},
    options:{indexAxis:"y",responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{beginAtZero:true,grid:{color:"#edf1ef"},ticks:{callback:value=>fmt(value)}},y:{grid:{display:false}}}}
  });
}
function openOpportunity(issue,regions){
  const fieldMap={missing_coordinates:"missing_coordinates_count",missing_type:"missing_type_count",nonstandard_type:"nonstandard_type_count",nonstandard_position:"nonstandard_position_count",missing_position:"missing_position_count",missing_diameter:"missing_diameter_count",diameter_unreadable:"diameter_unreadable_count",ambiguous_diameter:"ambiguous_diameter_count",possible_inch_value:"possible_inch_value_count",co_located:"co_located_group_count"};
  const key=fieldMap[issue];
  const ranked=[...regions].sort((a,b)=>Number(b.summary?.quality?.[key]||0)-Number(a.summary?.quality?.[key]||0));
  const target=ranked.find(region=>Number(region.summary?.quality?.[key]||0)>0);
  if(target){
    byId("issue-filter").value=issue;
    selectRegion(target.slug);
  }
}
function subregionTypeLabel(item){
  const labels={
    council_area:"Council area",
    principal_area:"Principal area",
    local_government_district:"Local government district",
    unitary_authority:"Unitary authority",
    non_metropolitan_district:"District",
    metropolitan_district:"Metropolitan district",
    inner_london_borough:"Inner London borough",
    outer_london_borough:"Outer London borough",
    sui_generis:"City of London"
  };
  return labels[item?.admin_type]||"Local-authority area";
}
function updateSubregionControl(regionSlug, selected="all"){
  const region=overview.regions.find(item=>item.slug===regionSlug);
  const available=subregions.filter(item=>item.region_slug===regionSlug);
  const control=byId("subregion-control");
  const select=byId("subregion");
  control.hidden=available.length===0;
  select.innerHTML='<option value="all">All of '+escapeHtml(region?.name||"this region")+'</option>'+
    available.map(item=>{
      const ready=Boolean(item.generated_at)&&item.status==="ready";
      const detail=ready?fmt(item.summary?.active_count||0)+" hydrants":"awaiting data";
      return '<option value="'+escapeHtml(item.slug)+'" '+(ready?"":"disabled")+'>'+escapeHtml(item.name)+' · '+detail+'</option>';
    }).join("");
  select.value=available.some(item=>item.slug===selected)?selected:"all";
}
function renderSubregionRows(regionSlug){
  const available=subregions.filter(item=>item.region_slug===regionSlug);
  const panel=byId("subregion-panel");
  panel.hidden=available.length===0;
  if(!available.length)return;
  byId("subregion-rows").innerHTML=available.map(item=>{
    const active=Number(item.summary?.active_count||0);
    const ageHours=item.generated_at?(Date.now()-new Date(item.generated_at).getTime())/3600000:Infinity;
    const stale=item.status==="ready"&&ageHours>36;
    const status=item.refresh_status==="failed"?"Last attempt failed":stale?"Snapshot is stale":item.refresh_status==="success"?"Successful":item.status==="ready"?"Snapshot available":"Awaiting first collection";
    const statusClass=item.refresh_status==="failed"?"failed":stale?"stale":item.status==="ready"?"":"waiting";
    const refreshed=item.generated_at?formatDate(item.generated_at):"—";
    const detail=item.refresh_status==="failed"&&item.last_error?" title='"+escapeHtml(item.last_error)+"'":"";
    return "<tr><td><button class='subregion-open' type='button' data-subregion='"+escapeHtml(item.slug)+"'>"+escapeHtml(item.name)+"</button></td>"+
      "<td>"+(item.generated_at?fmt(active):"—")+"</td><td>"+refreshed+"</td>"+
      "<td><span class='status "+statusClass+"'"+detail+">"+status+"</span></td></tr>";
  }).join("");
  byId("subregion-rows").querySelectorAll("button[data-subregion]").forEach(button=>
    button.addEventListener("click",()=>selectSubregion(button.dataset.subregion))
  );
}
async function loadScope({slug,name,scope,metadata,parentRegionSlug=null}){
  const requestSequence=++latestScopeRequest;
  activeScope={slug,name,scope};
  showExplore();
  byId("explore-landing").hidden=true;
  byId("region-detail").hidden=false;
  byId("region-title").textContent=name;
  byId("updated").textContent="Loading "+name+"…";
  byId("region-refresh").textContent="";
  currentElements=[];
  currentHistory=[];
  visibleRows=ROWS_PAGE_SIZE;
  byId("queue-status").textContent="Loading mapped hydrants…";
  byId("rows").innerHTML='<tr><td colspan="7">Loading mapped hydrants…</td></tr>';
  byId("load-more").hidden=true;
  try{
    const cacheKey=scope+":"+slug;
    const cache=scope==="subregion"?subregionSnapshots:regionSnapshots;
    const basePath=scope==="subregion"?"data/subregions/":"data/regions/";
    const emptySnapshot={region:{name,slug},scope,generated_at:null,osm_data_timestamp:null,summary:{active_count:0,legacy_count:0,disused_count:0,breakdowns:{type:{}},coverage:[]},elements:[],signs:[]};
    let snapshot=cache[slug];
    if(!snapshot){
      try{
        snapshot=await json(basePath+slug+"/snapshot.json");
      }catch(error){
        const expectedFirstCollection=error.status===404&&metadata?.status!=="ready"&&!metadata?.generated_at;
        if(!expectedFirstCollection)throw error;
        snapshot=emptySnapshot;
      }
    }
    if(requestSequence!==latestScopeRequest)return;
    let history;
    try{
      history=await json(basePath+slug+"/history.json");
    }catch(error){
      const noHistoryExpected=error.status===404&&metadata?.status!=="ready"&&!Number(metadata?.history_points||0);
      if(!noHistoryExpected)throw error;
      history={records:[]};
    }
    if(requestSequence!==latestScopeRequest)return;
    cache[slug]=snapshot;
    currentElements=snapshot.elements||[];
    currentHistory=history.records||[];
    const quality=qualitySummary(currentElements);
    setRegionStats(snapshot,quality);
    const active=Number(snapshot.summary?.active_count||0);
    const gpsPresent=active-Number(quality.missing_coordinates_count||0);
    byId("region-gps").textContent=active?pct(gpsPresent/active*100):"—";
    byId("region-position").textContent=active?pct(fieldCount(snapshot.summary||{},"position")/active*100):"—";
    byId("region-diameter").textContent=active?pct(fieldCount(snapshot.summary||{},"diameter")/active*100):"—";
    byId("region-sign").textContent=fmt(quality.diameter_unreadable_count||0);
    const lastSuccess=snapshot.generated_at?"Last successful snapshot "+formatDate(snapshot.generated_at):"No successful snapshot yet.";
    const lastAttempt=metadata?.last_attempted_at?" Last attempt "+formatDate(metadata.last_attempted_at)+".":"";
    const failed=metadata?.refresh_status==="failed"?(metadata.last_error||"The latest attempt failed; the previous successful snapshot has been retained."):"";
    const stale=snapshot.generated_at&&(Date.now()-new Date(snapshot.generated_at).getTime())>36*3600000;
    const parent=parentRegionSlug?overview.regions.find(item=>item.slug===parentRegionSlug):null;
    const parentLabel=parent?" Council-area view within "+parent.name+".":"";
    byId("region-refresh").textContent=lastSuccess+lastAttempt+(failed?" Latest refresh failed.":stale?" Snapshot is more than 36 hours old.":"")+parentLabel;
    byId("progress-title").textContent=name;
    byId("region-refresh").title=failed;
    byId("updated").textContent="OSM data timestamp "+(snapshot.osm_data_timestamp||"unavailable")+".";
    byId("search").value="";
    renderLocalOpportunities();
    renderHistory(currentHistory,snapshot);
    drawMap(currentElements);
    drawDetailCharts(snapshot.summary||{});
    renderRows();
  }catch(error){
    if(requestSequence!==latestScopeRequest)return;
    currentElements=[];
    currentHistory=[];
    Object.values(charts).forEach(chart=>chart.destroy());
    charts={};
    setStat("one","Mapped active hydrants","—","Snapshot unavailable");
    setStat("two","Valid coordinates present","—","Snapshot unavailable");
    setStat("three","Physical position recorded","—","Snapshot unavailable");
    setStat("four","Main diameter recorded","—","Snapshot unavailable");
    byId("region-gps").textContent="—";
    byId("region-position").textContent="—";
    byId("region-diameter").textContent="—";
    byId("region-sign").textContent="—";
    byId("region-opportunities").textContent="Data unavailable.";
    byId("region-refresh").textContent="Could not load the expected snapshot or history. "+error.message;
    byId("updated").textContent="Data loading failed. Check the connection and reload this area.";
    byId("queue-status").textContent="No register rows are shown because the data could not be loaded.";
    byId("rows").innerHTML='<tr><td colspan="7">Data could not be loaded. '+escapeHtml(error.message)+'</td></tr>';
    byId("load-more").hidden=true;
    byId("history-empty").hidden=false;
    byId("history-chart-wrap").hidden=true;
    byId("history-empty").textContent="History is unavailable because the dashboard could not load the data.";
    try{drawMap([]);}catch(_){}
  }
}
async function selectRegion(slug){
  const region=overview.regions.find(item=>item.slug===slug);
  if(!region)return;
  byId("region").value=slug;
  updateSubregionControl(slug,"all");
  renderSubregionRows(slug);
  await loadScope({slug:region.slug,name:region.name,scope:"region",metadata:region});
}
async function selectSubregion(slug){
  const subregion=subregions.find(item=>item.slug===slug);
  if(!subregion)return;
  const parent=overview.regions.find(item=>item.slug===subregion.region_slug);
  if(!parent)return;
  byId("region").value=parent.slug;
  updateSubregionControl(parent.slug,slug);
  renderSubregionRows(parent.slug);
  await loadScope({
    slug:subregion.slug,
    name:subregion.name+" · "+subregionTypeLabel(subregion),
    scope:"subregion",
    metadata:subregion,
    parentRegionSlug:parent.slug
  });
}
function renderLocalOpportunities(){
  const flagged=currentElements.filter(element=>qualityFlags(element).length>0).length;
  byId("region-opportunities").textContent=flagged
    ?fmt(flagged)+" of "+fmt(currentElements.length)+" mapped objects have review prompts."
    :"No review prompts from the current checks.";
}
function renderHistory(records,snapshot){
  const hasTrend=records.length>1;
  byId("trend").hidden=!hasTrend;
  byId("history-chart-wrap").hidden=!hasTrend;
  byId("history-empty").hidden=hasTrend;
  if(!hasTrend){
    const baseline=records[0];
    const date=baseline?.date||snapshot.generated_at?.slice(0,10);
    byId("history-empty").textContent=baseline?"Baseline established "+date+" at "+fmt(baseline.active_count)+" active hydrants. A trend will appear after a later day's refresh.":"No successful baseline has been recorded yet.";
    byId("history-note").textContent="A trend needs at least two daily observations.";
    return;
  }
  byId("history-note").textContent="Daily snapshots. A region's first successful collection is its baseline.";
  setChart("trend",{
    type:"line",
    data:{labels:records.map(item=>item.date),datasets:[{label:"Active hydrants",data:records.map(item=>item.active_count),borderColor:"#176b62",backgroundColor:"rgba(23,107,98,.1)",fill:true,tension:.18,pointRadius:3}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{y:{beginAtZero:false,grid:{color:"#edf1ef"}},x:{grid:{display:false}}}}
  });
}
function lifecycleStatus(status){
  return ({active:"Active",legacy:"Legacy tag",disused:"Disused"})[status]||"Unknown";
}
function lifecycleClass(status){
  return ({active:"active",legacy:"legacy",disused:"disused"})[status]||"unknown";
}
function drawMap(elements){
  if(map){map.remove();map=null;}
  map=L.map("map",{preferCanvas:true}).setView([54.5,-3.2],7);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"© OpenStreetMap contributors",maxZoom:19}).addTo(map);
  const renderer=L.canvas({padding:.5});
  const points=[];
  elements.forEach(element=>{
    if(!hasCoordinates(element))return;
    const tags=element.tags||{};
    const status=element.status||"unknown";
    const markerStyle=status==="legacy"
      ?{color:"#98601c",fillColor:"#d59a43",fillOpacity:.9,weight:1}
      :status==="disused"
        ?{color:"#69767b",fillColor:"#aeb9bd",fillOpacity:.55,weight:1,dashArray:"3 2"}
        :{color:"#125c55",fillColor:"#2e8c7f",fillOpacity:.82,weight:1};
    const marker=L.circleMarker([element.lat,element.lon],{renderer,radius:4,...markerStyle}).addTo(map);
    marker.bindPopup("<strong>"+escapeHtml(lifecycleStatus(status))+"</strong> · "+escapeHtml(tags["fire_hydrant:type"]||"Fire hydrant")+"<br>"+
      "Ground position: "+escapeHtml(positionDisplay(tags["fire_hydrant:position"]))+"<br>"+
      "Main diameter: "+escapeHtml(diameterDisplay(tags))+"<br>"+
      "GPS: "+escapeHtml(coordinateDisplay(element))+"<br>"+
      "<a target='_blank' rel='noopener' href='https://www.openstreetmap.org/"+encodeURIComponent(element.type)+"/"+encodeURIComponent(element.id)+"'>Open OSM object</a>");
    points.push([element.lat,element.lon]);
  });
  if(points.length)map.fitBounds(points,{padding:[18,18]});
  setTimeout(()=>map&&map.invalidateSize(),0);
}
function drawDetailCharts(summary){
  const types=summary.breakdowns?.type||{};
  setChart("types",{
    type:"doughnut",
    data:{labels:Object.keys(types),datasets:[{data:Object.values(types),backgroundColor:["#176b62","#419487","#83b9ae","#c2dcd4","#e3eee9","#a65c14"]}]},
    options:{responsive:true,maintainAspectRatio:false,plugins:{legend:{position:"bottom",labels:{boxWidth:11,usePointStyle:true}}}}
  });
  const quality=summary.coverage||[];
  setChart("quality",{
    type:"bar",
    data:{labels:quality.map(item=>item.label),datasets:[{label:"Tagged (%)",data:quality.map(item=>item.percentage),backgroundColor:"#287a70",borderRadius:3}]},
    options:{indexAxis:"y",responsive:true,maintainAspectRatio:false,plugins:{legend:{display:false}},scales:{x:{beginAtZero:true,max:100,grid:{color:"#edf1ef"},ticks:{callback:value=>value+"%"}},y:{grid:{display:false}}}}
  });
}
function renderRows(){
  const query=byId("search").value.trim().toLowerCase();
  const selected=byId("issue-filter").value;
  const matches=currentElements.filter(element=>{
    const flags=qualityFlags(element);
    const issueMatch=selected==="all"||(selected==="flagged"?flags.length>0:flags.includes(selected));
    return issueMatch&&(!query||JSON.stringify(element).toLowerCase().includes(query));
  });
  if(currentLocation){
    matches.sort((a,b)=>distanceMetres(a)-distanceMetres(b)||objectKey(a).localeCompare(objectKey(b)));
  }
  const shown=matches.slice(0,visibleRows);
  const remaining=matches.length-shown.length;
  const orderNote=currentLocation?" Nearest hydrants first (straight-line distance).":"";
  byId("queue-status").textContent="Showing "+fmt(shown.length)+" of "+fmt(matches.length)+" matching hydrants"+
    (remaining>0?" ("+fmt(remaining)+" remaining).":".")+orderNote;
  const loadMore=byId("load-more");
  loadMore.hidden=remaining<=0;
  if(remaining>0)loadMore.textContent="Show next "+fmt(Math.min(ROWS_PAGE_SIZE,remaining))+" hydrants ("+fmt(remaining)+" remaining)";
  if(!shown.length){
    byId("rows").innerHTML='<tr><td colspan="7">No hydrants match this filter in the current snapshot.</td></tr>';
    return;
  }
  byId("rows").innerHTML=shown.map(element=>{
    const tags=element.tags||{};
    const flags=qualityFlags(element);
    const flagHtml=flags.length?flags.map(flag=>'<span class="flag '+(flag==="co_located"?"co-located":"")+'" title="'+escapeHtml(ISSUE_NOTES[flag])+'">'+escapeHtml(ISSUE_LABELS[flag])+"</span>").join(" "):'<span class="muted">No review prompt</span>';
    const url="https://www.openstreetmap.org/"+encodeURIComponent(element.type)+"/"+encodeURIComponent(element.id);
    return "<tr><td data-label='OSM object'><a class='object-link' target='_blank' rel='noopener' href='"+url+"'>"+escapeHtml(element.type+"/"+element.id)+" ↗</a></td>"+
      "<td data-label='Status'><span class='status lifecycle "+lifecycleClass(element.status)+"'>"+lifecycleStatus(element.status)+"</span></td>"+
      "<td data-label='GPS coordinates'>"+escapeHtml(coordinateDisplay(element))+"</td>"+
      "<td data-label='Distance'>"+escapeHtml(distanceDisplay(element))+"</td>"+
      "<td data-label='Ground position'>"+escapeHtml(positionDisplay(tags["fire_hydrant:position"]))+"</td>"+
      "<td data-label='Main diameter' title='Recorded OSM value: "+escapeHtml(tags["fire_hydrant:diameter"]||"not recorded")+"'>"+escapeHtml(diameterDisplay(tags))+"</td>"+
      "<td data-label='Review prompts'><div class='flag-list'>"+flagHtml+"</div></td></tr>";
  }).join("");
}
async function start(){
  try{
    overview=await json("data/overview.json");
    subregions=overview.subregions||[];
    const selector=byId("region");
    overview.regions.forEach(region=>{
      const option=document.createElement("option");
      option.value=region.slug;
      option.textContent=region.name;
      selector.append(option);
    });
    selector.addEventListener("change",()=>{
      if(selector.value==="uk"){
        activeScope=null;
        renderOverview();
      }else if(selector.value){
        selectRegion(selector.value);
      }else{
        showExplore();
      }
    });
    byId("subregion").addEventListener("change",()=>byId("subregion").value==="all"?selectRegion(byId("region").value):selectSubregion(byId("subregion").value));
    byId("nav-explore").addEventListener("click",showExplore);
    byId("nav-progress").addEventListener("click",showProgress);
    byId("region-sort").addEventListener("change",renderRegionRows);
    byId("issue-filter").addEventListener("change",()=>{visibleRows=ROWS_PAGE_SIZE;renderRows();});
    byId("search").addEventListener("input",()=>{visibleRows=ROWS_PAGE_SIZE;renderRows();});
    byId("load-more").addEventListener("click",()=>{visibleRows+=ROWS_PAGE_SIZE;renderRows();});
    byId("nearest-location").addEventListener("click",toggleLocationSort);
    renderRegionPicker();
    showExplore();
    byId("explore-landing").hidden=false;
    byId("region-detail").hidden=true;
  }catch(error){
    byId("updated").textContent="Data could not be loaded: "+error.message;
    byId("coverage-status").textContent="The dashboard could not load its regional data.";
    byId("region-picker").textContent="Regional data could not be loaded.";
  }
}
start();
