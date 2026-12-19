const fmt=n=>Number(n||0).toLocaleString("en-GB");
let elements=[], map=null, charts={};
const byId=id=>document.getElementById(id);
function escapeHtml(value){return String(value??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));}
function chart(id,config){if(charts[id])charts[id].destroy();charts[id]=new Chart(byId(id),config);}
async function json(path){const response=await fetch(path);if(!response.ok)throw new Error("Could not load "+path+" ("+response.status+")");return response.json();}
async function start(){
  try{
    const overview=await json("data/overview.json");
    const selector=byId("region");
    for(const region of overview.regions){const option=document.createElement("option");option.value=region.slug;option.textContent=region.name;selector.append(option);}
    selector.addEventListener("change",()=>showSelection(overview,selector.value));
    byId("search").addEventListener("input",renderRows);
    showSelection(overview,"uk");
  }catch(error){byId("updated").textContent="Data could not be loaded: "+error.message;}
}
function setKpis(summary,added){
  byId("active").textContent=fmt(summary.active_count);
  byId("legacy").textContent=fmt(summary.legacy_count);
  byId("disused").textContent=fmt(summary.disused_count);
  byId("added").textContent=added===null||added===undefined?"—":fmt(added);
}
function showSelection(overview,slug){
  if(slug==="uk"){
    byId("uk-overview").hidden=false;byId("region-detail").hidden=true;
    setKpis(overview.summary,overview.latest_added_to_active_set);
    byId("updated").textContent=overview.generated_at?"Overview generated "+new Date(overview.generated_at).toLocaleString():"Waiting for first regional collection.";
    byId("coverage-status").textContent=overview.ready_region_count+" of "+overview.region_count+" regions have a successful snapshot.";
    renderRegionRows(overview.regions);
    chart("regions",{type:"bar",data:{labels:overview.regions.map(r=>r.name),datasets:[{label:"Active hydrants",data:overview.regions.map(r=>r.summary?.active_count||0),backgroundColor:"#3b8295"}]},options:{indexAxis:"y",responsive:true,scales:{x:{beginAtZero:true}}}});
    return;
  }
  loadRegion(slug,overview.regions.find(r=>r.slug===slug));
}
async function loadRegion(slug,regionStatus){
  try{
    const emptySnapshot={region:{name:regionStatus?.name||slug},generated_at:null,osm_data_timestamp:null,summary:{active_count:0,legacy_count:0,disused_count:0,breakdowns:{type:{}},coverage:[]},elements:[]};
    const [snapshot,history]=await Promise.all([
      json("data/regions/"+slug+"/snapshot.json").catch(()=>emptySnapshot),
      json("data/regions/"+slug+"/history.json").catch(()=>({records:[]}))
    ]);
    byId("uk-overview").hidden=true;byId("region-detail").hidden=false;
    setKpis(snapshot.summary,history.records?.slice(-1)[0]?.added_to_active_set);
    const refreshed=snapshot.generated_at?"Last successful refresh "+new Date(snapshot.generated_at).toLocaleString():"No successful refresh yet.";
    const failed=regionStatus?.refresh_status==="failed"?" Latest attempt failed: "+(regionStatus.last_error||"see Actions log"):"";
    byId("updated").textContent=snapshot.region.name+" · "+refreshed+" · OSM data "+(snapshot.osm_data_timestamp||"timestamp unavailable")+"."+failed;
    elements=snapshot.elements||[];
    drawMap();drawCharts(history.records||[],snapshot.summary||{});renderRows();
  }catch(error){byId("updated").textContent="Regional data could not be loaded: "+error.message;}
}
function renderRegionRows(regions){
  byId("region-rows").innerHTML=regions.map(r=>{
    const status=r.refresh_status==="failed"?"Last attempt failed":r.refresh_status==="success"?"Successful":"Awaiting first attempt";
    const detail=r.refresh_status==="failed"&&r.last_error?" — "+escapeHtml(r.last_error):"";
    return "<tr><td>"+escapeHtml(r.name)+"</td><td>"+fmt(r.summary?.active_count)+"</td><td>"+(r.generated_at?new Date(r.generated_at).toLocaleString():"—")+"</td><td>"+status+detail+"</td></tr>";
  }).join("");
}
function drawMap(){
  if(map){map.remove();map=null;}
  map=L.map("map").setView([54.5,-3.2],7);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"© OpenStreetMap contributors",maxZoom:19}).addTo(map);
  const points=[];
  elements.forEach(e=>{
    if(e.lat===null||e.lon===null||e.lat===undefined||e.lon===undefined)return;
    const marker=L.circleMarker([e.lat,e.lon],{radius:5,color:"#176b87"}).addTo(map);
    marker.bindPopup("<b>"+escapeHtml(e.tags?.["fire_hydrant:type"]||"Hydrant")+"</b><br>"+escapeHtml(e.tags?.ref||"No reference")+"<br><a target='_blank' rel='noopener' href='https://www.openstreetmap.org/"+encodeURIComponent(e.type)+"/"+encodeURIComponent(e.id)+"'>Open OSM object</a>");
    points.push([e.lat,e.lon]);
  });
  if(points.length)map.fitBounds(points,{padding:[20,20]});
}
function drawCharts(records,summary){
  chart("trend",{type:"line",data:{labels:records.map(x=>x.date),datasets:[{label:"Active hydrants",data:records.map(x=>x.active_count),borderColor:"#176b87",tension:.2}]},options:{responsive:true,scales:{y:{beginAtZero:false}}}});
  const types=summary.breakdowns?.type||{};
  chart("types",{type:"doughnut",data:{labels:Object.keys(types),datasets:[{data:Object.values(types)}]}});
  const quality=summary.coverage||[];
  chart("quality",{type:"bar",data:{labels:quality.map(x=>x.label),datasets:[{label:"Tagged (%)",data:quality.map(x=>x.percentage),backgroundColor:"#3b8295"}]},options:{scales:{y:{beginAtZero:true,max:100}}}});
}
function renderRows(){
  const query=byId("search").value.toLowerCase();
  byId("rows").innerHTML=elements.filter(e=>JSON.stringify(e).toLowerCase().includes(query)).slice(0,500).map(e=>{
    const t=e.tags||{};
    return "<tr><td><a target='_blank' rel='noopener' href='https://www.openstreetmap.org/"+encodeURIComponent(e.type)+"/"+encodeURIComponent(e.id)+"'>"+escapeHtml(e.type+"/"+e.id)+"</a></td><td>"+escapeHtml(t["fire_hydrant:type"]||t.fire_hydrant||"—")+"</td><td>"+escapeHtml(t["fire_hydrant:position"]||"—")+"</td><td>"+escapeHtml(t.water_source||"—")+"</td><td>"+escapeHtml(t.ref||"—")+"</td></tr>";
  }).join("");
}
start();
