window.addEventListener("error",e=>{const el=document.getElementById("er");if(el)el.textContent="Script error: "+e.message});
window.addEventListener("unhandledrejection",e=>{const el=document.getElementById("er");if(el)el.textContent="Error: "+(e.reason&&e.reason.message||e.reason)});
/* ===== API CONFIG: change these if your endpoints differ ===== */
const API="https://accident-severity-prediction-rapd.onrender.com";
const PREDICT_PATH="/predict";
const HEALTH_PATH="/health";
const HEAT_PATH="/heatmap";
/* ============================================================== */

const $=i=>document.getElementById(i);
/* always start at the top and replay the intro on refresh, reopen and back/forward */
if("scrollRestoration" in history)history.scrollRestoration="manual";
scrollTo(0,0);
addEventListener("pageshow",e=>{if(e.persisted)location.reload()});
/* intro */
const IL=$("il");"ACCIDENT SEVERITY".split("").forEach((c,i)=>{const s=document.createElement("span");s.style.setProperty("--i",i);s.innerHTML=c===" "?"&nbsp;":c;IL.appendChild(s)});
let ended=false;
function endIntro(){if(ended)return;ended=true;$("intro").classList.add("go");setTimeout(()=>{$("intro").remove();document.body.classList.remove("lock");start()},1000)}
const RM=matchMedia("(prefers-reduced-motion: reduce)").matches;
function phase2(){if(ended)return;$("intro").classList.add("t2");$("ibf").style.width="100%";let n=0;const cv=setInterval(()=>{n=Math.min(100,n+3);$("inum").textContent=n+"%";if(n>=100)clearInterval(cv)},65)}
function startIntro(){$("intro").style.display="";setTimeout(phase2,RM?50:3000);setTimeout(endIntro,RM?2500:5400)}
$("intro").onclick=endIntro;
/* data */
const d0=new Date(),pad=n=>String(n).padStart(2,"0"),iso=d=>d.getFullYear()+"-"+pad(d.getMonth()+1)+"-"+pad(d.getDate());
const S={city:"Houston",auto:true,date:iso(d0),hour:d0.getHours(),flags:{junction:false,traffic_signal:false,crossing:false,stop:false,railway:false,roundabout:false}};
const RF=[["junction","Junction"],["traffic_signal","Traffic signal"],["crossing","Crossing"],["stop","Stop sign"],["railway","Railway"],["roundabout","Roundabout"]];
const IMP=["Low","Moderate","High","Very high"];
const mk=(p,t,f)=>{const b=document.createElement("button");b.className="c";b.textContent=t;b.onclick=f;$(p).appendChild(b);return b};
RF.forEach(([k,l])=>mk("rf",l,()=>{S.flags[k]=!S.flags[k];sync();chg()}).dataset.k=k);
$("r_hour").oninput=e=>{S.hour=parseInt(e.target.value);S.auto=false;sync();chg()};
$("dt").max=iso(new Date(d0.getTime()+15*864e5));
$("dt").onchange=e=>{if(e.target.value){S.date=e.target.value;S.auto=false;chg()}};
$("city").oninput=e=>{S.city=e.target.value.trim();chg(0,700)};
$("now").onclick=()=>{S.auto=true;chg(1)};
function sync(){$("r_hour").value=S.hour;$("o_hour").textContent=pad(S.hour)+":00";$("dt").value=S.date;
 document.querySelectorAll("#rf .c").forEach(b=>b.classList.toggle("s",!!S.flags[b.dataset.k]))}
const WG=[["Condition","c"],["Temperature","t"],["Humidity","h"],["Visibility","v"],["Wind","w"],["Rain","p"]];
$("wg").innerHTML=WG.map(([l,k])=>'<div><small>'+l+'</small><b id="w_'+k+'">--</b></div>').join("");
$("bars").innerHTML=[1,2,3,4].map(i=>'<div class="bar"><span>S'+i+'</span><div class="tr"><div class="fl" id="f'+i+'"></div></div><span id="p'+i+'">0%</span></div>').join("");
function go(id){$(id).scrollIntoView({behavior:"smooth"})}
document.querySelectorAll("[data-go]").forEach(b=>b.onclick=()=>go(b.dataset.go));
/* scroll effects (after intro) */
function start(){const secs=[...document.querySelectorAll("section")],links=[...document.querySelectorAll("#lk a")];
 const io=new IntersectionObserver(es=>es.forEach(e=>{e.target.classList.toggle("in",e.isIntersecting);if(e.isIntersecting)links.forEach((l,i)=>l.classList.toggle("on",secs[i]===e.target))}),{threshold:.3});
 secs.forEach(s=>io.observe(s))}
addEventListener("scroll",()=>{const m=document.documentElement.scrollHeight-innerHeight,p=m>0?scrollY/m:0;$("pg").style.width=p*100+"%";$("bg").style.setProperty("--h",(-p*70)+"deg")},{passive:true});
document.addEventListener("pointermove",e=>{const b=$("bg").style;b.setProperty("--mx",e.clientX/innerWidth*100+"%");b.setProperty("--my",e.clientY/innerHeight*100+"%")});
/* inference */
let tm,rid=0,LAST=null;function chg(n,w){clearTimeout(tm);tm=setTimeout(predict,n?0:(w||350))}
const WMO={0:"Clear",1:"Mostly clear",2:"Partly cloudy",3:"Overcast",45:"Fog",48:"Rime fog",51:"Light drizzle",53:"Drizzle",55:"Heavy drizzle",56:"Freezing drizzle",57:"Freezing drizzle",61:"Light rain",63:"Rain",65:"Heavy rain",66:"Freezing rain",67:"Freezing rain",71:"Light snow",73:"Snow",75:"Heavy snow",77:"Snow grains",80:"Rain showers",81:"Rain showers",82:"Heavy showers",85:"Snow showers",86:"Snow showers",95:"Thunderstorm",96:"Thunderstorm, hail",99:"Thunderstorm, hail"};
const geoCache={};
async function geocode(city){
 const k=city.toLowerCase();if(geoCache[k])return geoCache[k];
 const r=await fetch("https://geocoding-api.open-meteo.com/v1/search?count=1&language=en&format=json&name="+encodeURIComponent(city));
 const j=await r.json();
 if(!j.results||!j.results.length)throw new Error('City "'+city+'" was not found. Try another spelling.');
 return geoCache[k]=j.results[0]}
const r1=(v,n)=>v==null?null:Math.round(v*Math.pow(10,n))/Math.pow(10,n);
async function getWeather(g){
 const fv="temperature_2m,relative_humidity_2m,surface_pressure,visibility,wind_speed_10m,precipitation,weather_code,is_day";
 const av="temperature_2m,relative_humidity_2m,surface_pressure,wind_speed_10m,precipitation,weather_code";
 const common="&latitude="+g.latitude+"&longitude="+g.longitude+"&timezone=auto&temperature_unit=fahrenheit&wind_speed_unit=mph&precipitation_unit=inch";
 let url,mode,date,hour;
 if(S.auto){mode="live";url="https://api.open-meteo.com/v1/forecast?hourly="+fv+"&current=temperature_2m&forecast_days=2"+common}
 else{date=S.date;hour=S.hour;
  const old=date<iso(new Date(d0.getTime()-80*864e5));
  mode=old?"historical":(date<iso(d0)?"historical":"forecast");
  url=(old?"https://archive-api.open-meteo.com/v1/archive":"https://api.open-meteo.com/v1/forecast")+"?hourly="+(old?av:fv)+"&start_date="+date+"&end_date="+date+common}
 const r=await fetch(url);const j=await r.json();
 if(!r.ok||j.error)throw new Error("Weather service error: "+(j.reason||r.status));
 const H=j.hourly;let idx;
 if(S.auto){const ct=j.current.time;date=ct.slice(0,10);hour=parseInt(ct.slice(11,13),10);idx=H.time.findIndex(t=>t.slice(0,13)===ct.slice(0,13));if(idx<0)idx=hour}
 else idx=hour;
 const at=k=>H[k]?H[k][idx]:null;
 const temp=at("temperature_2m"),hum=at("relative_humidity_2m"),hpa=at("surface_pressure"),vism=at("visibility"),wind=at("wind_speed_10m"),rain=at("precipitation"),code=at("weather_code"),isDay=at("is_day");
 return{mode,date,hour,
  temp:r1(temp,1),hum:r1(hum,0),pres:hpa==null?null:r1(hpa*0.02953,2),vis:vism==null?null:r1(vism/1609.34,1),wind:r1(wind,1),rain:r1(rain,2),
  code,cond:WMO[code]||"Unknown",night:isDay==null?(hour<6||hour>=19):isDay===0}}
async function apiPaths(){try{const r=await fetch(API+"/openapi.json");const j=await r.json();return Object.keys(j.paths||{}).join(", ")}catch(e){return null}}
function parseResult(d){
 const num=x=>typeof x==="number"&&isFinite(x);
 if(d&&typeof d==="object"&&!Array.isArray(d)){["result","data","output","response"].forEach(k=>{if(d[k]&&typeof d[k]==="object"&&!Array.isArray(d[k]))d=Object.assign({},d,d[k])})}
 const tryP=v=>{
  if(Array.isArray(v)&&v.length===1&&Array.isArray(v[0]))return tryP(v[0]);
  if(Array.isArray(v)&&v.length===4&&v.every(num))return v.slice();
  if(v&&typeof v==="object"&&!Array.isArray(v)){const ks=Object.keys(v);if(ks.length===4&&ks.every(k=>num(v[k]))){ks.sort((a,b)=>(parseInt(a.replace(/\D/g,""),10)||0)-(parseInt(b.replace(/\D/g,""),10)||0));return ks.map(k=>v[k])}}
  return null};
 let probs=Array.isArray(d)?tryP(d):null;
 if(!probs&&d&&typeof d==="object"){for(const k of Object.keys(d)){probs=tryP(d[k]);if(probs)break}}
 let raw=null;
 if(d&&typeof d==="object"){for(const k of ["severity","Severity","prediction","predicted_severity","predicted_class","class","label","pred"]){if(d[k]!=null){const n=parseInt(String(d[k]).replace(/\D/g,""),10);if(!isNaN(n)){raw=n;break}}}}
 let sev=null;
 if(probs){const s=probs.reduce((a,b)=>a+b,0);if(s>1.5)probs=probs.map(v=>v/100);sev=probs.indexOf(Math.max.apply(null,probs))+1}
 else if(raw!=null)sev=raw===0?1:raw;
 if(sev==null)throw new Error("The API replied, but I could not find the severity in it: "+JSON.stringify(d).slice(0,200));
 return{sev:Math.min(4,Math.max(1,sev)),probs:probs||[0,0,0,0]}}
async function predict(){
 if(!S.city){$("er").textContent="Type a city to begin.";return}
 const id=++rid;LAST=null;$("save").disabled=true;$("sv").textContent="";$("er").textContent="";$("wh").textContent="Fetching weather...";
 const ctl=new AbortController(),to=setTimeout(()=>ctl.abort(),90000);
 try{
  $("lab").textContent="Finding city...";const g=await geocode(S.city);if(id!==rid)return;$("lab").textContent="Getting weather...";
  const w=await getWeather(g);if(id!==rid)return;
  const f=(v,u)=>v==null?"n/a":v+u;
  $("w_c").textContent=w.cond;$("w_t").textContent=f(w.temp," F");$("w_h").textContent=f(w.hum,"%");$("w_v").textContent=f(w.vis," mi");$("w_w").textContent=f(w.wind," mph");$("w_p").textContent=f(w.rain," in");
  const loc=[g.name,g.admin1,g.country].filter(Boolean).join(", ");
  $("wh").textContent=({live:"Live weather",forecast:"Forecast",historical:"Past weather"})[w.mode]+" - "+loc;
  if(S.auto){S.date=w.date;S.hour=w.hour;sync()}
  const vis=w.vis==null?10:w.vis,rain=w.rain==null?0:w.rain;
  const body={
   Start_Lat:g.latitude,Start_Lng:g.longitude,
   Temperature_F:w.temp==null?60:w.temp,Humidity:w.hum==null?50:w.hum,Pressure:w.pres==null?29.92:w.pres,
   Visibility:vis,Wind_Speed:w.wind==null?0:w.wind,Precipitation:rain,
   Junction:!!S.flags.junction,Traffic_Signal:!!S.flags.traffic_signal,Crossing:!!S.flags.crossing,Stop:!!S.flags.stop,Railway:!!S.flags.railway,Roundabout:!!S.flags.roundabout,
   Hour:w.hour,DayOfWeek:(new Date(w.date+"T12:00:00").getDay()+6)%7,Month:parseInt(w.date.slice(5,7),10),
   Night:w.night,Adverse_Weather:rain>0||vis<5||(w.code!=null&&w.code>=45),Distance:0};
  $("lab").textContent="Asking the model...";$("er").textContent="If the server was asleep, the first answer can take up to a minute.";console.log("POST",API+PREDICT_PATH,body);
  const r=await fetch(API+PREDICT_PATH,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body),signal:ctl.signal});
  const raw=await r.text();let d;try{d=JSON.parse(raw)}catch(_){d=null}
  console.log("Response",r.status,raw);
  if(id!==rid)return;
  $("er").textContent="";
  if(!r.ok){
   let msg="API error "+r.status+" on "+PREDICT_PATH;
   if(d&&typeof d.detail==="string")msg+=": "+d.detail;
   else if(d&&Array.isArray(d.detail))msg+=": "+d.detail.map(x=>(x.loc||[]).join(".")+" "+x.msg).join("; ");
   if(r.status===404||r.status===405){const p=await apiPaths();if(p)msg+=". This API has: "+p}
   throw new Error(msg)}
  const res=parseResult(d);
  LAST={city:g.name,location:loc,date:w.date,hour:w.hour,severity:res.sev,probabilities:res.probs,
   details:{condition:w.cond,temperature_f:w.temp,humidity_pct:w.hum,visibility_mi:w.vis,wind_speed_mph:w.wind,precipitation_in:w.rain,roads:RF.filter(x=>S.flags[x[0]]).map(x=>x[1])}};
  $("save").disabled=false;
  res.probs.forEach((v,i)=>{$("f"+(i+1)).style.width=v*100+"%";$("p"+(i+1)).textContent=(v*100).toFixed(1)+"%"});
  let k=0;const iv=setInterval(()=>{$("sev").textContent="S"+(1+Math.floor(Math.random()*4));if(++k>6){clearInterval(iv);$("sev").textContent="S"+res.sev}},35);
  $("sev").classList.remove("pop");void $("sev").offsetWidth;$("sev").classList.add("pop");
  $("lab").textContent=IMP[res.sev-1]+" severity";
  showRisk(res.probs);heat(body);
 }catch(e){
  console.error(e);
  if(id===rid){
   let m=e.message;
   if(e.name==="AbortError")m="The API took too long to respond. Try again in a moment.";
   else if(e instanceof TypeError)m="Could not reach the API or the weather service. This is usually CORS or a network problem. Open the browser console (F12) for details.";
   $("er").textContent=m;$("wh").textContent="Weather"}
 }finally{clearTimeout(to)}}

/* ===== risk score (0-100) and weekday x hour heatmap ===== */
function riskOf(p){const s=p.reduce((a,b)=>a+b,0);if(!(s>0))return null;const e=p.reduce((a,v,i)=>a+v*(i+1),0)/s;return{e,score:(e-1)/3*100}}
const hue=t=>Math.round(120*(1-Math.max(0,Math.min(1,t))));
function showRisk(p){const rk=riskOf(p);
 if(!rk){$("rsv").textContent="--";$("rsf").style.width="0";$("rsx").textContent="Expected severity -- out of 4";return}
 $("rsv").textContent=Math.round(rk.score);$("rsf").style.width=rk.score+"%";$("rsf").style.background="hsl("+hue(rk.score/100)+",75%,58%)";
 $("rsx").textContent="Expected severity "+rk.e.toFixed(2)+" out of 4. Predicted level: S"+(p.indexOf(Math.max.apply(null,p))+1)}
const DN=["Mon","Tue","Wed","Thu","Fri","Sat","Sun"];
let hid=0,HM=null;
async function heat(body){
 const id=++hid;HM=null;$("hmd").textContent="Building heatmap...";$("hms").textContent="";
 try{
  const r=await fetch(API+HEAT_PATH,{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)});
  let d=null;try{d=await r.json()}catch(_){}
  if(id!==hid)return;
  if(!r.ok||!d||!d.scores)throw new Error(r.status===404?"The API has no /heatmap route yet. Deploy the updated main.py.":errText(r,d));
  HM=d;drawHeat(body)
 }catch(e){if(id===hid){$("hmg").textContent="";$("hmd").textContent=e instanceof TypeError?"Could not reach the API for the heatmap.":e.message}}}
function drawHeat(body){
 const g=$("hmg"),d=HM,flat=d.scores.flat(),lo=Math.min.apply(null,flat),hi=Math.max.apply(null,flat),span=hi-lo||1;
 const dow=body.DayOfWeek,hr=body.Hour;g.textContent="";
 const mkc=(cls,txt)=>{const x=document.createElement("div");x.className=cls;if(txt!=null)x.textContent=txt;g.appendChild(x);return x};
 const info=(di,h)=>DN[di]+" "+pad(h)+":00. Risk score "+d.scores[di][h].toFixed(1)+", predicted severity S"+d.severity[di][h]+" (expected "+d.expected[di][h].toFixed(2)+" out of 4)";
 mkc("hd");for(let h=0;h<24;h++)mkc("hd",pad(h));
 let mn=[0,0],mx=[0,0];
 for(let di=0;di<7;di++){mkc("dl",DN[di]);
  for(let h=0;h<24;h++){const s=d.scores[di][h],c=mkc("ce"+(di===dow&&h===hr?" cur":""),Math.round(s));
   c.style.background="hsl("+hue((s-lo)/span)+",75%,58%)";c.title=info(di,h);
   c.onmouseenter=c.onclick=()=>{$("hmd").textContent=info(di,h)};
   if(s<d.scores[mn[0]][mn[1]])mn=[di,h];if(s>d.scores[mx[0]][mx[1]])mx=[di,h]}}
 const chip=t=>{const s=document.createElement("span");s.textContent=t;return s};
 const hs=$("hms");hs.textContent="";
 hs.appendChild(chip("Safest slot: "+DN[mn[0]]+" "+pad(mn[1])+":00 (score "+d.scores[mn[0]][mn[1]].toFixed(1)+", S"+d.severity[mn[0]][mn[1]]+")"));
 hs.appendChild(chip("Riskiest slot: "+DN[mx[0]]+" "+pad(mx[1])+":00 (score "+d.scores[mx[0]][mx[1]].toFixed(1)+", S"+d.severity[mx[0]][mx[1]]+")"));
 $("hmd").textContent="Your selection is outlined in white. "+info(dow,hr)}
/* ===== login, history ===== */
const TK="severity_token";
let TOKEN=null,USER=null,mode="login";
try{TOKEN=localStorage.getItem(TK)}catch(_){}
function store(t){TOKEN=t;try{t?localStorage.setItem(TK,t):localStorage.removeItem(TK)}catch(_){}}
async function api(path,opt){opt=opt||{};opt.headers=Object.assign({"Content-Type":"application/json"},opt.headers||{});
 if(TOKEN)opt.headers.Authorization="Bearer "+TOKEN;
 const r=await fetch(API+path,opt);let d=null;try{d=await r.json()}catch(_){}return{r,d}}
function errText(r,d){return d&&typeof d.detail==="string"?d.detail:(d&&Array.isArray(d.detail)?d.detail.map(x=>x.msg).join("; "):"Something went wrong ("+r.status+")")}
function expired(){store(null);location.reload()}
function setMode(m){mode=m;const su=m==="signup";
 $("a_name_w").style.display=su?"":"none";$("a_title").textContent=su?"Create your account":"Welcome back";
 $("a_go").textContent=su?"Sign up":"Log in";$("a_pw").autocomplete=su?"new-password":"current-password";
 $("a_sw").textContent=su?"Already have an account? Log in":"New here? Create an account";$("a_er").textContent=""}
$("a_sw").onclick=()=>setMode(mode==="login"?"signup":"login");
$("a_form").onsubmit=async e=>{e.preventDefault();
 const name=$("a_name").value.trim(),email=$("a_email").value.trim(),password=$("a_pw").value,btn=$("a_go");
 $("a_er").textContent="";
 if(mode==="signup"&&!name){$("a_er").textContent="Please enter your name.";return}
 if(!email||!password){$("a_er").textContent="Please enter your email and password.";return}
 if(mode==="signup"&&password.length<8){$("a_er").textContent="Password must be at least 8 characters.";return}
 const label=btn.textContent;btn.disabled=true;btn.textContent="Please wait...";
 $("a_st").textContent="The server may take up to a minute to wake up the first time.";
 try{const{r,d}=await api(mode==="signup"?"/auth/signup":"/auth/login",{method:"POST",body:JSON.stringify(mode==="signup"?{name,email,password}:{email,password})});
  if(!r.ok||!d||!d.token)throw new Error(errText(r,d));
  store(d.token);USER=d.user;showApp();
 }catch(err){$("a_er").textContent=err instanceof TypeError?"Could not reach the server. Check your connection and try again.":err.message;
  btn.disabled=false;btn.textContent=label;$("a_st").textContent=""}};
$("logout").onclick=()=>{store(null);location.reload()};
function showApp(){
 $("auth").remove();
 $("uname").textContent=USER.name+(USER.role==="admin"?" (Admin)":"");
 if(USER.role==="admin"){$("nav_admin").style.display="";$("admin").style.display="";loadAdmin()}
 startIntro();sync();fetch(API+HEALTH_PATH).catch(()=>{});predict();loadHistory()
}
(async()=>{
 if(!TOKEN)return;
 $("a_form").classList.add("chk");$("a_st").textContent="Checking your session... (the server may be waking up)";
 try{const{r,d}=await api("/auth/me");
  if(r.ok&&d&&d.name){USER=d;showApp();return}
  if(r.status===401)store(null);else $("a_er").textContent=errText(r,d);
 }catch(e){$("a_er").textContent="Could not reach the server. Check your connection and try again."}
 $("a_form").classList.remove("chk");$("a_st").textContent=""})();
$("save").onclick=async()=>{if(!LAST)return;$("save").disabled=true;$("sv").textContent="Saving...";
 try{const{r,d}=await api("/history",{method:"POST",body:JSON.stringify(LAST)});
  if(r.status===401){expired();return}
  if(!r.ok)throw new Error(errText(r,d));
  $("sv").textContent="Saved to your history.";loadHistory();
 }catch(e){$("sv").textContent=e instanceof TypeError?"Could not reach the server.":e.message;$("save").disabled=false}};
async function loadHistory(){
 try{const{r,d}=await api("/history");if(r.status===401){expired();return}
  if(!r.ok||!Array.isArray(d))throw new Error("x");renderHistory(d)
 }catch(e){$("hl").textContent="Could not load your history."}}
function renderHistory(items){
 const box=$("hl");box.textContent="";
 if(!items.length){const p=document.createElement("p");p.className="lead";p.textContent="Nothing saved yet. Make a prediction and press Save to my history.";box.appendChild(p);return}
 items.slice(0,20).forEach(it=>{
  const row=document.createElement("div");row.className="hr";
  const b=document.createElement("b");b.textContent="S"+it.severity;
  const a=document.createElement("span");a.textContent=it.location||it.city;
  const t=document.createElement("span");t.textContent=(it.date||"")+(it.hour!=null?" at "+pad(it.hour)+":00":"");
  const w=it.details||{};const sm=document.createElement("small");
  sm.textContent=[w.condition,w.temperature_f!=null?w.temperature_f+" F":null,(w.roads&&w.roads.length)?w.roads.join(", "):null].filter(Boolean).join(" | ");
  const act=document.createElement("div");act.className="hr-act";
  const inp=document.createElement("input");inp.className="fi note-in";inp.placeholder="Add a note...";inp.value=it.note||"";
  const sv=document.createElement("button");sv.className="c";sv.type="button";sv.textContent="Save note";
  sv.onclick=async()=>{sv.disabled=true;const{r}=await api("/history/"+it.id,{method:"PUT",body:JSON.stringify({note:inp.value})});sv.disabled=false;sv.textContent=r.ok?"Saved":"Error";setTimeout(()=>sv.textContent="Save note",1200)};
  const del=document.createElement("button");del.className="c";del.type="button";del.textContent="Delete";
  del.onclick=async()=>{del.disabled=true;const{r}=await api("/history/"+it.id,{method:"DELETE"});if(r.ok)loadHistory();else del.disabled=false};
  act.append(inp,sv,del);
  row.append(b,a,t,sm,act);box.appendChild(row)
 })
}
async function loadAdmin(){
 const box=$("admin_stats");
 try{
  const{r,d}=await api("/admin/stats");
  if(!r.ok)throw new Error();
  const br=Object.entries(d.severity_breakdown||{}).map(([k,v])=>k+": "+v).join(" | ")||"No data";
  box.innerHTML="<div><h3>Total users</h3><p>"+d.total_users+"</p></div><div><h3>Saved predictions</h3><p>"+d.total_predictions+"</p></div><div><h3>Severity breakdown</h3><p>"+br+"</p></div>";
 }catch(e){box.innerHTML="<p class='lead'>Could not load admin stats.</p>"}
}
