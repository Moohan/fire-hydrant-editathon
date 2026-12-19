"use strict";
const fmt=value=>Number(value||0).toLocaleString("en-GB");
const pct=value=>Number(value||0).toFixed(1)+"%";
const byId=id=>document.getElementById(id);
const STANDARD_TYPES=new Set(["underground","pillar","wall","pipe"]);
const STANDARD_POSITIONS=new Set(["green","sidewalk","lane","parking_lot"]);
const UNCERTAIN_DIAMETER_MARKERS=["prob","unknown","nn","fixme","?",";"];
const ISSUE_LABELS={
  missing_type:"Missing type",
  missing_position:"Missing position",
  nonstandard_type:"Unusual type value",
  nonstandard_position:"Unusual position value",
  ambiguous_diameter:"Uncertain diameter value",
  co_located:"Same coordinates as another object"
};
const ISSUE_NOTES={
  missing_type:"No hydrant type is recorded. Add one only when it can be established.",
  missing_position:"No position is recorded. Check the visible location before adding a value.",
  nonstandard_type:"The value is outside the commonly documented type values; it may still have local meaning.",
  nonstandard_position:"The value is outside the documented position values. Check for a typo or descriptive note.",
  ambiguous_diameter:"The diameter contains a comment-like or uncertain value. Verify the source before changing it.",
  co_located:"Another mapped hydrant has exactly the same coordinates. Check whether both objects represent separate features."
};
let overview=null;
let regionSnapshots={};
let currentElements=[];
let currentHistory=[];
let currentRegion=null;
let currentIssueFilter="flagged";
let map=null;
let charts={};
let coLocatedKeys=new Set();

async function json(path){
  const response=await fetch(path,{cache:"no-store"});
  if(!response.ok)throw new Error("Could not load "+path+" ("+response.status+")");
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
function qualityFlags(element){
  if(element.status!=="active")return [];
  const tags=element.tags||{};
  const type=tags["fire_hydrant:type"]||tags.fire_hydrant||"";
  const position=tags["fire_hydrant:position"]||"";
  const diameter=String(tags["fire_hydrant:diameter"]||"").trim().toLowerCase();
  const flags=[];
  if(!type)flags.push("missing_type");
  else if(!STANDARD_TYPES.has(type))flags.push("nonstandard_type");
  if(!position)flags.push("missing_position");
  else if(!STANDARD_POSITIONS.has(position))flags.push("nonstandard_position");
  if(diameter&&UNCERTAIN_DIAMETER_MARKERS.some(marker=>diameter.includes(marker)))flags.push("ambiguous_diameter");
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
  const totals={missing_type_count:0,missing_position_count:0,nonstandard_type_count:0,nonstandard_position_count:0,ambiguous_diameter_count:0,co_located_group_count:0,co_located_object_count:coLocatedKeys.size};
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
  const totals={missing_type_count:0,missing_position_count:0,nonstandard_type_count:0,nonstandard_position_count:0,ambiguous_diameter_count:0,co_located_group_count:0,co_located_object_count:0};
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
  setStat("one","Mapped active hydrants",fmt(summary.active_count),"Objects tagged emergency=fire_hydrant");
  setStat("two","Regions with data",overview.ready_region_count+" / "+overview.region_count,"Successful regional snapshots");
  setStat("three","Type recorded",pct(fieldPercentage(summary,"type")),"Of mapped active hydrants");
  setStat("four","Position recorded",pct(fieldPercentage(summary,"position")),"Of mapped active hydrants");
}
function setRegionStats(snapshot,quality){
  const summary=snapshot.summary||{};
  const active=Number(summary.active_count||0);
  const typePct=active?fieldCount(summary,"type")/active*100:0;
  const positionPct=active?fieldCount(summary,"position")/active*100:0;
  setStat("one","Mapped active hydrants",snapshot.generated_at?fmt(active):"—",snapshot.generated_at?"Current regional snapshot":"No successful collection yet");
  setStat("two","Type recorded",snapshot.generated_at?pct(typePct):"—","Of mapped active hydrants");
  setStat("three","Position recorded",snapshot.generated_at?pct(positionPct):"—","Of mapped active hydrants");
  setStat("four","Objects flagged for review",snapshot.generated_at?fmt(flaggedObjectCount(snapshot.elements||[])):"—","One or more review prompts");
}
function renderOpportunityCards(quality,regions){
  const definitions=[
    ["missing_type_count","Missing type","Objects without a type value","missing_type"],
    ["missing_position_count","Missing position","Objects without a position value","missing_position"],
    ["nonstandard_type_count","Unusual type","Values to check against tagging guidance","nonstandard_type"],
    ["nonstandard_position_count","Unusual position","Values to check for typos or notes","nonstandard_position"],
    ["ambiguous_diameter_count","Uncertain diameter","Comment-like values to verify","ambiguous_diameter"],
    ["co_located_group_count","Co-located groups","Locations with multiple mapped objects","co_located"]
  ];
  byId("opportunity-cards").innerHTML=definitions.map(([key,label,note,issue])=>{
    const count=Number(quality[key]||0);
    return '<button class="opportunity-card" type="button" data-issue="'+issue+'" '+(count?"":"disabled")+"><strong>"+fmt(count)+"</strong><span>"+label+"</span><small>"+note+"</small></button>";
  }).join("");
  byId("opportunity-cards").querySelectorAll("button[data-issue]").forEach(button=>{
    button.addEventListener("click",()=>openOpportunity(button.dataset.issue,regions));
  });
}
function renderRegionRows(){
  const sort=byId("region-sort").value;
  const rows=[...overview.regions];
  const count=(region,key)=>Number(region.summary?.quality?.[key]||0);
  rows.sort((a,b)=>{
    if(sort==="name")return a.name.localeCompare(b.name);
    if(sort==="type")return (b.summary.active_count-fieldCount(b.summary,"type"))-(a.summary.active_count-fieldCount(a.summary,"type"));
    if(sort==="position")return (b.summary.active_count-fieldCount(b.summary,"position"))-(a.summary.active_count-fieldCount(a.summary,"position"));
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
    return "<tr><td><button class='region-open' type='button' data-region='"+escapeHtml(region.slug)+"'>"+escapeHtml(region.name)+"</button></td>"+
      "<td>"+fmt(summary.active_count)+"</td><td>"+pct(fieldPercentage(summary,"type"))+"</td><td>"+pct(fieldPercentage(summary,"position"))+"</td>"+
      "<td>"+formatBaselineChange(region.change_since_baseline,region.history_points)+"</td>"+
      "<td>"+fmt(totalReviewPrompts(region))+"</td><td>"+refreshed+"</td><td><span class='status "+statusClass+"'"+detail+">"+status+"</span></td></tr>";
  }).join("");
  byId("region-rows").querySelectorAll("button[data-region]").forEach(button=>button.addEventListener("click",()=>selectRegion(button.dataset.region)));
}
function totalReviewPrompts(region){
  const q=region.summary?.quality||{};
  return ["missing_type_count","missing_position_count","nonstandard_type_count","nonstandard_position_count","ambiguous_diameter_count","co_located_object_count"].reduce((sum,key)=>sum+Number(q[key]||0),0);
}
function formatBaselineChange(value,historyPoints){
  if(historyPoints<2||value===null||value===undefined)return "Baseline";
  const amount=Number(value);
  return (amount>0?"+":"")+fmt(amount);
}
function formatDate(value){
  return new Date(value).toLocaleString("en-GB",{dateStyle:"medium",timeStyle:"short"});
}
function renderOverview(){
  byId("uk-overview").hidden=false;
  byId("region-detail").hidden=true;
  setOverviewStats();
  const quality=aggregateQuality(overview.regions);
  byId("coverage-status").textContent=overview.ready_region_count+" of "+overview.region_count+" regions have successful snapshots. Review flags describe mapped data only.";
  byId("updated").textContent="Overview built "+formatDate(overview.generated_at)+". Regional snapshots are collected separately.";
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
  const fieldMap={missing_type:"missing_type_count",missing_position:"missing_position_count",nonstandard_type:"nonstandard_type_count",nonstandard_position:"nonstandard_position_count",ambiguous_diameter:"ambiguous_diameter_count",co_located:"co_located_group_count"};
  const key=fieldMap[issue];
  const ranked=[...regions].sort((a,b)=>Number(b.summary?.quality?.[key]||0)-Number(a.summary?.quality?.[key]||0));
  const target=ranked.find(region=>Number(region.summary?.quality?.[key]||0)>0);
  if(target){
    currentIssueFilter=issue;
    byId("issue-filter").value=issue;
    selectRegion(target.slug);
  }
}
async function selectRegion(slug){
  const region=overview.regions.find(item=>item.slug===slug);
  if(!region)return;
  byId("region").value=slug;
  byId("uk-overview").hidden=true;
  byId("region-detail").hidden=false;
  byId("region-title").textContent=region.name;
  byId("updated").textContent="Loading "+region.name+"…";
  try{
    const emptySnapshot={region:{name:region.name,slug},generated_at:null,osm_data_timestamp:null,summary:{active_count:0,legacy_count:0,disused_count:0,breakdowns:{type:{}},coverage:[]},elements:[]};
    const snapshot=regionSnapshots[slug]||await json("data/regions/"+slug+"/snapshot.json").catch(()=>emptySnapshot);
    regionSnapshots[slug]=snapshot;
    const history=await json("data/regions/"+slug+"/history.json").catch(()=>({records:[]}));
    currentRegion=region;
    currentElements=snapshot.elements||[];
    currentHistory=history.records||[];
    const quality=qualitySummary(currentElements);
    setRegionStats(snapshot,quality);
    byId("legacy-count").textContent=fmt(snapshot.summary?.legacy_count);
    byId("disused-count").textContent=fmt(snapshot.summary?.disused_count);
    byId("flagged-count").textContent=fmt(flaggedObjectCount(currentElements));
    byId("duplicate-count").textContent=fmt(quality.co_located_group_count);
    const lastSuccess=snapshot.generated_at?"Last successful snapshot "+formatDate(snapshot.generated_at):"No successful snapshot yet.";
    const lastAttempt=region.last_attempted_at?" Last attempt "+formatDate(region.last_attempted_at)+".":"";
    const failed=region.refresh_status==="failed"?" The latest attempt failed; this view retains the previous successful snapshot. "+(region.last_error||""):"";
    const stale=snapshot.generated_at&&(Date.now()-new Date(snapshot.generated_at).getTime())>36*3600000;
    byId("region-refresh").textContent=lastSuccess+lastAttempt+(failed?" Latest refresh failed.":stale?" Snapshot is more than 36 hours old.":"");
    byId("region-refresh").title=failed;
    byId("updated").textContent="OSM data timestamp "+(snapshot.osm_data_timestamp||"unavailable")+".";
    byId("search").value="";
    renderLocalOpportunities(quality);
    renderHistory(currentHistory,snapshot);
    drawMap(currentElements);
    drawDetailCharts(snapshot.summary||{});
    renderRows();
  }catch(error){
    byId("region-refresh").textContent="Regional snapshot could not be loaded.";
    byId("updated").textContent=error.message;
  }
}
function renderLocalOpportunities(quality){
  const definitions=[
    ["missing_type_count","Missing type"],
    ["missing_position_count","Missing position"],
    ["nonstandard_type_count","Unusual type"],
    ["nonstandard_position_count","Unusual position"],
    ["ambiguous_diameter_count","Uncertain diameter"],
    ["co_located_group_count","Co-located groups"]
  ];
  byId("region-opportunities").innerHTML=definitions.filter(([key])=>quality[key]>0).map(([key,label])=>'<span class="local-opportunity">'+fmt(quality[key])+" "+label+"</span>").join("")||'<span class="local-opportunity">No review prompts from these checks</span>';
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
function drawMap(elements){
  if(map){map.remove();map=null;}
  map=L.map("map",{preferCanvas:true}).setView([54.5,-3.2],7);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"© OpenStreetMap contributors",maxZoom:19}).addTo(map);
  const renderer=L.canvas({padding:.5});
  const points=[];
  elements.forEach(element=>{
    if(element.lat===null||element.lon===null||element.lat===undefined||element.lon===undefined)return;
    const marker=L.circleMarker([element.lat,element.lon],{renderer,radius:4,color:"#125c55",weight:1,fillColor:"#2e8c7f",fillOpacity:.75}).addTo(map);
    const tags=element.tags||{};
    marker.bindPopup("<strong>"+escapeHtml(tags["fire_hydrant:type"]||"Fire hydrant")+"</strong><br>"+
      "Position: "+escapeHtml(tags["fire_hydrant:position"]||"Not recorded")+"<br>"+
      "Reference: "+escapeHtml(tags.ref||"Not recorded")+"<br>"+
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
  const shown=matches.slice(0,250);
  byId("queue-status").textContent="Showing "+fmt(shown.length)+" of "+fmt(matches.length)+" matching hydrants"+(matches.length>250?" (first 250 shown; refine the search to narrow the list).":".");
  if(!shown.length){
    byId("rows").innerHTML='<tr><td colspan="5">No hydrants match this filter in the current snapshot.</td></tr>';
    return;
  }
  byId("rows").innerHTML=shown.map(element=>{
    const tags=element.tags||{};
    const flags=qualityFlags(element);
    const flagHtml=flags.length?flags.map(flag=>'<span class="flag '+(flag==="co_located"?"co-located":"")+'" title="'+escapeHtml(ISSUE_NOTES[flag])+'">'+escapeHtml(ISSUE_LABELS[flag])+"</span>").join(" "):'<span class="muted">No review prompt</span>';
    const url="https://www.openstreetmap.org/"+encodeURIComponent(element.type)+"/"+encodeURIComponent(element.id);
    return "<tr><td><a class='object-link' target='_blank' rel='noopener' href='"+url+"'>"+escapeHtml(element.type+"/"+element.id)+" ↗</a></td>"+
      "<td>"+escapeHtml(tags["fire_hydrant:type"]||tags.fire_hydrant||"—")+"</td>"+
      "<td>"+escapeHtml(tags["fire_hydrant:position"]||"—")+"</td>"+
      "<td>"+escapeHtml(tags["fire_hydrant:diameter"]||"—")+"</td>"+
      "<td><div class='flag-list'>"+flagHtml+"</div></td></tr>";
  }).join("");
}
async function start(){
  try{
    overview=await json("data/overview.json");
    const selector=byId("region");
    overview.regions.forEach(region=>{
      const option=document.createElement("option");
      option.value=region.slug;
      option.textContent=region.name;
      selector.append(option);
    });
    selector.addEventListener("change",()=>selector.value==="uk"?renderOverview():selectRegion(selector.value));
    byId("region-sort").addEventListener("change",renderRegionRows);
    byId("issue-filter").addEventListener("change",()=>{currentIssueFilter=byId("issue-filter").value;renderRows();});
    byId("search").addEventListener("input",renderRows);
    renderOverview();
  }catch(error){
    byId("updated").textContent="Data could not be loaded: "+error.message;
    byId("coverage-status").textContent="The dashboard could not load its regional data.";
  }
}
start();
