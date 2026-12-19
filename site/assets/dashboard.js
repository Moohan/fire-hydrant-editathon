const fmt=n=>Number(n||0).toLocaleString("en-GB");
const esc=v=>String(v??"").replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
const $=id=>document.getElementById(id);
let regions=[],snapshots={},histories={},elements=[],map,markers,charts={};
async function jsonOrEmpty(url){try{const r=await fetch(url);return r.ok?await r.json():{}}catch(e){return {}}}
async function start(){
 try{
  const index=await jsonOrEmpty("data/regions.json");regions=index.regions||[];
  $("region").insertAdjacentHTML("beforeend",regions.map(r=>"<option value='"+esc(r.slug)+"'>"+esc(r.name)+"</option>").join(""));
  await Promise.all(regions.map(async r=>{
   const [s,h]=await Promise.all([jsonOrEmpty("data/regions/"+r.slug+"/snapshot.json"),jsonOrEmpty("data/regions/"+r.slug+"/history.json")]);
   snapshots[r.slug]=s;histories[r.slug]=h;
  }));
  map=L.map("map").setView([54.5,-3.2],5);
  L.tileLayer("https://{s}.tile.openstreetmap.org/{z}/{x}/{y}.png",{attribution:"© OpenStreetMap contributors",maxZoom:19}).addTo(map);
  markers=L.layerGroup().addTo(map);
  $("region").addEventListener("change",render);$("search").addEventListener("input",renderRows);render();
 }catch(e){$("updated").textContent="Data could not be loaded: "+e.message}
}
function dataForSelection(){
 const slug=$("region").value;
 if(slug!=="uk"){const r=regions.find(x=>x.slug===slug),s=snapshots[slug]||{};return {snapshots:[s],histories:[histories[slug]||{}],elements:s.elements||[]}}
 return {snapshots:regions.map(r=>snapshots[r.slug]||{}),histories:regions.map(r=>histories[r.slug]||{}),elements:regions.flatMap(r=>(snapshots[r.slug]||{}).elements||[])};
}
function summarise(items){
 const active=items.filter(e=>e.status==="active"),types={};
 active.forEach(e=>{const t=e.tags?.["fire_hydrant:type"]||e.tags?.fire_hydrant||"unspecified";types[t]=(types[t]||0)+1});
 const fields=[["Type",["fire_hydrant:type","fire_hydrant"]],["Position",["fire_hydrant:position"]],["Water Source",["water_source","fire_hydrant:water_source"]],["Pressure",["fire_hydrant:pressure"]],["Diameter",["fire_hydrant:diameter"]],["Flow Capacity",["fire_hydrant:flow_capacity"]],["Reference",["ref"]],["Manufacturer",["manufacturer"]],["Access",["access"]]];
 const coverage=fields.map(([label,keys])=>{const n=active.filter(e=>keys.some(k=>e.tags?.[k])).length;return {label,percentage:active.length?Math.round(n*1000/active.length)/10:0}});
 return {active:active.length,legacy:items.filter(e=>e.status==="legacy").length,disused:items.filter(e=>e.status==="disused").length,types,coverage};
}
function trendRecords(d){
 if($("region").value!=="uk")return (d.histories[0]?.records||[]).map(x=>({date:x.date,count:x.active_count}));
 const byDate=new Map();
 d.histories.forEach((h,i)=>(h.records||[]).forEach(r=>{if(!byDate.has(r.date))byDate.set(r.date,Array(regions.length).fill(null));byDate.get(r.date)[i]=r.active_count}));
 const latest=Array(regions.length).fill(0);
 return [...byDate.keys()].sort().map(date=>{byDate.get(date).forEach((n,i)=>{if(n!==null)latest[i]=n});return {date,count:latest.reduce((a,b)=>a+b,0)}});
}
function render(){
 const d=dataForSelection();elements=d.elements;const s=summarise(elements);
 $("active").textContent=fmt(s.active);$("legacy").textContent=fmt(s.legacy);$("disused").textContent=fmt(s.disused);
 $("added").textContent=fmt(d.histories.reduce((n,h)=>n+Number((h.records||[]).slice(-1)[0]?.added_to_active_set||0),0));
 if($("region").value==="uk")$("updated").textContent=d.snapshots.filter(x=>x.generated_at).length+" of "+regions.length+" regions have a successful snapshot. Each refresh is independent.";
 else $("updated").textContent=d.snapshots[0].generated_at?"Last successful refresh: "+new Date(d.snapshots[0].generated_at).toLocaleString():"No successful refresh yet for this region.";
 $("region-status").innerHTML=regions.map(r=>{const x=snapshots[r.slug]||{};return "<div class='status-item'><strong>"+esc(r.name)+"</strong><span>"+(x.generated_at?"Updated "+new Date(x.generated_at).toLocaleDateString("en-GB"):"Awaiting first successful refresh")+"</span><b>"+fmt(x.summary?.active_count)+" active</b></div>"}).join("");
 drawMap();drawCharts(trendRecords(d),s);renderRows();
}
function drawMap(){
 markers.clearLayers();const pts=elements.filter(e=>Number.isFinite(e.lat)&&Number.isFinite(e.lon)),renderer=L.canvas();
 pts.slice(0,20000).forEach(e=>{const m=L.circleMarker([e.lat,e.lon],{renderer,radius:4,color:"#176b87",weight:1,fillOpacity:.65}).addTo(markers),t=e.tags||{};m.bindPopup("<b>"+esc(t["fire_hydrant:type"]||"Fire hydrant")+"</b><br>"+esc(t.ref||"No reference")+"<br><a target='_blank' rel='noopener' href='https://www.openstreetmap.org/"+encodeURIComponent(e.type)+"/"+encodeURIComponent(e.id)+"'>Open OSM object</a>")});
 if(pts.length){if($("region").value==="uk")map.setView([54.5,-3.2],5);else map.fitBounds(pts.map(e=>[e.lat,e.lon]),{padding:[20,20],maxZoom:12})}
}
function drawCharts(records,s){
 Object.values(charts).forEach(c=>c.destroy());charts={};
 charts.trend=new Chart($("trend"),{type:"line",data:{labels:records.map(x=>x.date),datasets:[{label:"Active hydrants",data:records.map(x=>x.count),borderColor:"#176b87",tension:.2}]},options:{responsive:true,scales:{y:{beginAtZero:false}}}});
 charts.types=new Chart($("types"),{type:"doughnut",data:{labels:Object.keys(s.types),datasets:[{data:Object.values(s.types)}]}});
 charts.quality=new Chart($("quality"),{type:"bar",data:{labels:s.coverage.map(x=>x.label),datasets:[{label:"Tagged (%)",data:s.coverage.map(x=>x.percentage),backgroundColor:"#3b8295"}]},options:{scales:{y:{beginAtZero:true,max:100}}}});
}
function renderRows(){
 const q=$("search").value.toLowerCase(),matches=elements.filter(e=>JSON.stringify(e).toLowerCase().includes(q));
 $("rows").innerHTML=matches.slice(0,500).map(e=>{const t=e.tags||{},url="https://www.openstreetmap.org/"+encodeURIComponent(e.type)+"/"+encodeURIComponent(e.id);return "<tr><td><a target='_blank' rel='noopener' href='"+url+"'>"+esc(e.type+"/"+e.id)+"</a></td><td>"+esc(t["fire_hydrant:type"]||t.fire_hydrant||"—")+"</td><td>"+esc(t["fire_hydrant:position"]||"—")+"</td><td>"+esc(t.water_source||"—")+"</td><td>"+esc(t.ref||"—")+"</td></tr>"}).join("");
 $("row-count").textContent="Showing "+fmt(Math.min(matches.length,500))+" of "+fmt(matches.length)+" matching objects.";
}
start();
