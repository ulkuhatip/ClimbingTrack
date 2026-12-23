// ClimbTrack web panel. Coach: Canlı Antrenman · Sporcular · Antrenman Programları. Athlete: Programım · Geçmişim · Gelişimim.
// Plain ES modules, no framework. Every value comes from the local API; the browser never invents measurements.
import {Figure} from "./figure.js";
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard"};
const EXERCISES=["pushup","squat","plank","hang"];
const REP=new Set(["pushup","squat","pullup"]);
const unitOf=ex=>REP.has(ex)?"tekrar":"sn";
const STCOL=["#5ab0ff","#ffa857"];
const ORIGIN={ornek:"Örnek geçmiş",cihaz:"Cihaz ölçümü"};
async function api(path,body){
  const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  const x=await r.json().catch(()=>({}));if(!r.ok)throw Error(x.error||"İstek başarısız");return x}
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs||{}))if(v!=null&&v!==false)e.setAttribute(k,v);
  for(const k of kids.flat())if(k!=null&&k!==false)e.append(k instanceof Node?k:String(k));return e}
const NS="http://www.w3.org/2000/svg";function s_(tag,a={},text){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const fmt=(v,d=1)=>v==null||Number.isNaN(Number(v))?"—":Number(v).toFixed(d);
const num=v=>v==null?"—":Number.isInteger(Number(v))?String(Number(v)):fmt(v,1);
const fmtDate=s=>s?new Date(s).toLocaleString("tr-TR",{dateStyle:"medium",timeStyle:"short"}):"—";
const fmtDay=s=>s?new Date(s).toLocaleDateString("tr-TR",{day:"numeric",month:"short"}):"—";
setInterval(()=>{$("clock").textContent=new Date().toLocaleTimeString("tr-TR")},1000);

// ---------------- auth & routing ----------------
let auth={authenticated:false,user_id:null,role:null,name:null,local:true};
const isAthlete=()=>auth.role==="athlete";
const PAGES={coach:["live","athletes","programs"],athlete:["program","history","progress"]};
let page=null,timers=[];
function route(){
  const allowed=PAGES[isAthlete()?"athlete":"coach"],req=location.hash.slice(1);
  page=allowed.includes(req)?req:allowed[0];
  for(const p of [...PAGES.coach,...PAGES.athlete])$("page-"+p).hidden=p!==page;
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.dataset.page===page));
  if(!auth.authenticated)return;
  if(page==="live")requestAnimationFrame(()=>stations.forEach(s=>s.fig.resize()));
  if(page==="athletes")loadAthletes();
  if(page==="programs")loadProgramsPage();
  if(page==="program")loadMyProgram();
  if(page==="history"||page==="progress")loadMine();
}
window.addEventListener("hashchange",route);

// ---------------- Canlı Antrenman ----------------
const DELAY=450;             // ms: play samples slightly behind real time so motion is smooth (data arrives 5x/s)
let focus=null;
const stations=[1,2].map(i=>{
  const node=$("stationTpl").content.firstElementChild.cloneNode(true);node.classList.add("st"+i);$("stations").append(node);
  const q=c=>node.querySelector("."+c);q("sname").textContent="İstasyon "+i;
  q("focusBtn").onclick=()=>setFocus(focus===i?null:i);
  return {i,node,q,fig:new Figure(q("fig"),{accent:STCOL[i-1]}),buf:[],offset:null,boot:null,live:{},setsKey:""};
});
function setFocus(i){
  focus=i;$("stations").classList.toggle("focused",i!=null);
  for(const s of stations){s.node.classList.toggle("focus",s.i===i);s.node.classList.toggle("compact",i!=null&&s.i!==i);
    s.q("focusBtn").textContent=s.i===i?"Geri":"İncele"}
  requestAnimationFrame(()=>stations.forEach(s=>s.fig.resize()));
}
const active=L=>!!L.user_id;
const moving=L=>active(L)&&L.connected&&L.sensor_ok;      // the figure moves only for a logged-in, connected, valid station
function stationText(s){
  const L=s.live,q=s.q,ex=L.exercise||"pushup",run=L.state==="RUN",on=active(L);
  s.node.classList.toggle("passive",!on);
  q("user").textContent=on?(L.user_name||L.name||L.user_id):"Pasif";
  q("ex").textContent=on?EXN[ex]||ex:"—";
  q("setno").textContent=on&&L.set_total?"SET "+Math.min(L.set_no||1,L.set_total)+"/"+L.set_total:"—";
  const st=q("state");
  if(!L.connected){st.textContent="Bağlantı yok";st.className="state chip bad"}
  else if(!on){st.textContent="Kart bekleniyor";st.className="state chip"}
  else if(run){st.textContent=L.armed?"Set sürüyor":"Başlangıç pozisyonu";st.className="state chip run"}
  else if(L.state==="REST"){st.textContent="Dinlenme";st.className="state chip rest"}
  else{st.textContent="Hazır";st.className="state chip ok"}
  q("dist").textContent=moving(L)&&L.distance!=null?fmt(L.distance)+" cm":"";
  if(REP.has(ex)){q("countLbl").textContent="Tekrar";q("count").textContent=on&&run?String(L.reps??0):"—";q("countSub").textContent=on&&run&&L.half_reps?"+ "+L.half_reps+" yarım":""}
  else{q("countLbl").textContent="Pozisyonda · sn";q("count").textContent=on&&run?fmt(L.hang||0):"—";q("countSub").textContent=on&&run?"en uzun "+fmt(L.hold_longest||0)+" sn":""}
  q("target").textContent=on&&L.target!=null?num(L.target):"—";q("targetLbl").textContent="Hedef · "+unitOf(ex);
  const done=run&&L.target?(REP.has(ex)?L.reps:(L.hold_longest||0)):0;
  q("bar").firstChild.style.width=on&&L.target?Math.min(100,done/L.target*100)+"%":"0%";
  q("bar").classList.toggle("over",on&&L.target>0&&done>L.target);
  q("elapsed").textContent=on&&run&&L.elapsed!=null?fmt(L.elapsed):"—";
  const resting=on&&L.state==="REST"&&L.rest!=null;
  q("rest").textContent=resting?Math.floor(L.rest)+" / "+num(L.rest_plan):on&&L.rest_plan!=null?"– / "+num(L.rest_plan):"—";
  q("rbar").firstChild.style.width=resting&&L.rest_plan?Math.min(100,L.rest/L.rest_plan*100)+"%":"0%";
  const ov=q("overlay");let msg="";
  if(!on)msg=L.connected?"Pasif · RFID kartı bekleniyor":"Pasif · cihaz bağlı değil";
  else if(!L.connected)msg="Bağlantı yok · figür durduruldu";
  else if(!L.sensor_ok)msg="Sensör ölçümü geçersiz · figür durduruldu";
  ov.textContent=msg;ov.classList.toggle("on",!!msg);
  // sets recorded in this RFID session (redrawn only when they change)
  const ss=on?L.session_sets||[]:[],key=JSON.stringify(ss)+on;
  if(key!==s.setsKey){s.setsKey=key;
    s.q("sessSets").replaceChildren(ss.length?setTable(ss):el("p",{class:"muted"},on?"Henüz set kaydedilmedi. Set, cihazda SW ile bitirildiğinde kaydedilir.":"Bu istasyonda açık oturum yok."))}
}
function setTable(ss){
  const t=el("table",{class:"mini"},el("thead",{},el("tr",{},el("th",{},"Hareket"),el("th",{},"Set"),el("th",{class:"num"},"Hedef"),el("th",{class:"num"},"Sonuç"),el("th",{},""))));
  const b=el("tbody");for(const x of ss){const ok=x.actual>=x.target;
    b.append(el("tr",{},el("td",{},EXN[x.exercise]||x.exercise),el("td",{},x.set_index),el("td",{class:"num"},num(x.target)+" "+unitOf(x.exercise)),
      el("td",{class:"num"},num(x.actual)),el("td",{},el("span",{class:"mark "+(ok?"ok":"miss")},ok?(x.actual>x.target?"hedef aşıldı":"hedef tuttu"):"altında"))))}
  t.append(b);return t}
function linkText(s){
  const L=s.live,node=document.querySelector(`.link[data-st="${s.i}"]`),t=node.querySelector(".ltext");
  node.classList.remove("on","warn","off");
  node.querySelector(".lrate").textContent=L.connected?fmt(L.rate_hz,1):"—";
  const ch=(L.channel||"").toUpperCase()||"?";
  if(!L.updated_at){t.textContent="Veri gelmedi · ESP32 bağlı değil";return}
  if(L.connected&&L.sensor_ok){node.classList.add("on");t.textContent="Bağlı · "+ch+" · "+(L.user_id?(L.user_name||L.user_id)+" aktif":"sporcu yok")}
  else if(L.connected){node.classList.add("warn");t.textContent="Bağlı · "+ch+" · sensör yanıtı yok"}
  else{node.classList.add("off");t.textContent=(L.status==="DISCONNECTED"?"USB köprüsü kapalı":"Veri akışı kesildi")+" · son veri "+(L.age_s!=null?fmtAge(L.age_s):"—")}
}
const fmtAge=a=>a<90?Math.round(a)+" sn önce":a<5400?Math.round(a/60)+" dk önce":Math.round(a/3600)+" sa önce";
let lastSampleId=0;
async function pollLive(){
  try{
    const x=await api("/api/live?after="+lastSampleId),now=performance.now();
    if(isAthlete())return renderMyLive(x.stations);
    for(const L of x.stations){const s=stations[L.station_id-1];if(!s)continue;s.live=L;linkText(s);stationText(s)}
    for(const p of x.samples){
      lastSampleId=Math.max(lastSampleId,p.id);const s=stations[p.station_id-1];if(!s)continue;
      if(s.boot!==p.boot){s.boot=p.boot;s.buf=[];s.offset=null}
      s.buf.push({t:p.device_ms,d:p.distance});
    }
    for(const s of stations){
      s.buf.sort((a,b)=>a.t-b.t);const last=s.buf[s.buf.length-1];
      if(last){const off=now-last.t;s.offset=s.offset==null||Math.abs(off-s.offset)>2000?off:Math.min(s.offset*0.9+off*0.1,off);s.buf=s.buf.filter(b=>b.t>last.t-25000)}
    }
  }catch(e){if(!isAthlete())for(const s of stations){s.live={...s.live,connected:false};linkText(s);stationText(s)}}
}
function valueAt(buf,t){   // linear interpolation between valid neighbours; null inside an invalid gap
  if(!buf.length)return null;let i=buf.findIndex(b=>b.t>=t);
  if(i===-1)return buf[buf.length-1].d;if(i===0)return buf[0].d;
  const a=buf[i-1],b=buf[i];if(a.d==null||b.d==null)return(t-a.t<b.t-t?a.d:b.d);
  return a.d+(b.d-a.d)*(t-a.t)/(b.t-a.t||1);
}
function drawSpark(c,buf,tEnd,cal,color){
  const w=c.clientWidth,h=c.clientHeight;if(!w)return;if(c.width!==w*2){c.width=w*2;c.height=h*2}
  const g=c.getContext("2d");g.setTransform(2,0,0,2,0,0);g.clearRect(0,0,w,h);
  const t0=tEnd-20000,pts=buf.filter(b=>b.t>=t0),cl=cal.filter(v=>v!=null),vals=pts.map(p=>p.d).filter(v=>v!=null).concat(cl);
  if(!pts.length){g.fillStyle="#5d6e79";g.font="12px system-ui";g.fillText("Ölçüm yok",10,h/2+4);return}
  const lo=Math.max(0,Math.min(...vals)-5),hi=Math.max(...vals)+5,X=t=>(t-t0)/20000*w,Y=v=>h-4-(v-lo)/(hi-lo||1)*(h-8);
  g.setLineDash([3,4]);g.strokeStyle="#3a4c58";g.lineWidth=1;for(const v of cl){g.beginPath();g.moveTo(0,Y(v));g.lineTo(w,Y(v));g.stroke()}
  g.setLineDash([]);g.strokeStyle=color;g.lineWidth=1.8;g.beginPath();let pen=false;
  for(const p of pts){if(p.d==null){pen=false;continue}const x=X(p.t),y=Y(p.d);pen?g.lineTo(x,y):g.moveTo(x,y);pen=true}g.stroke();
}
function phaseText(L,d){
  const ex=L.exercise;if(d==null||L.cal_a==null)return "";
  if(REP.has(ex)){const p=(d-L.cal_a)/(L.cal_b-L.cal_a);return "hareket "+Math.round(Math.max(0,Math.min(1,p))*100)+"%"}
  return d>=L.cal_a&&d<=L.cal_b?"pozisyonda":"pozisyon dışı";
}
let lastFrame=performance.now();
function frame(now){
  const dt=Math.max(0,Math.min(.1,(now-lastFrame)/1000));lastFrame=Math.max(lastFrame,now);
  if(page==="live")for(const s of stations){
    const L=s.live,ok=moving(L),tEnd=s.offset==null?0:now-s.offset-DELAY;
    const d=ok&&s.offset!=null?valueAt(s.buf,tEnd):null;
    s.fig.setMeasurement(L.exercise||"pushup",d,[L.cal_a,L.cal_b],ok&&d!=null);
    s.fig.frame(dt);s.q("phase").textContent=ok?phaseText(L,d):"";
    drawSpark(s.q("spark"),active(L)?s.buf:[],tEnd,[L.cal_a,L.cal_b],STCOL[s.i-1]);
  }
  requestAnimationFrame(frame);
}
window.addEventListener("resize",()=>stations.forEach(s=>s.fig.resize()));

// ---------------- progress charts & session history (shared by coach and athlete pages) ----------------
function sampleNote(ov){
  if(!ov.summary.ornek.sessions)return null;
  return el("div",{class:"banner info"},"Bu hesapta yerel demo için hazırlanmış örnek antrenman geçmişi var ("+ov.summary.ornek.sessions+" antrenman). "+
    "Cihazda yapılan antrenmanlar "+(ov.summary.cihaz.sessions?"("+ov.summary.cihaz.sessions+") ":"")+"ayrıca “Cihaz ölçümü” olarak işaretlenir; ikisi tek bir istatistikte birleştirilmez.")}
function progressStat(ov,ex){
  const c=ov.summary.cihaz.exercises[ex],o=ov.summary.ornek.exercises[ex],p=c||o,u=unitOf(ex);
  if(!p)return el("p",{class:"muted"},"Kayıt yok.");
  const ch=p.change,cls=ch>0?"up":ch<0?"down":"";
  return el("div",{class:"pstat"},
    el("div",{},el("span",{},"En iyi set"),el("b",{},num(p.last_best)+" "+u)),
    el("div",{},el("span",{},"İlk → son antrenman"),el("b",{class:"delta "+cls},p.sessions>1?(ch>0?"+":"")+num(ch)+" "+u:"—")),
    el("div",{},el("span",{},"Son hedef"),el("b",{},num(p.last_target)+" "+u+" · "+p.last_met+"/"+p.last_n+" set")),
    el("small",{class:"muted span3"},(c?ORIGIN.cihaz:ORIGIN.ornek)+" · "+p.sessions+" antrenman"+(c&&o?" (örnek geçmiş ayrı tutulur)":"")))}
function progressChart(series,ex){
  const W=520,H=190,L=38,R=10,T=14,B=26,svg=s_("svg",{viewBox:`0 0 ${W} ${H}`,role:"img","aria-label":EXN[ex]+" gelişim grafiği"});
  if(!series.length){svg.append(s_("text",{x:W/2,y:H/2,"text-anchor":"middle",fill:"#7f919d","font-size":13},"Bu hareket için kayıt yok"));return svg}
  const n=series.length,maxV=Math.max(...series.map(p=>Math.max(p.best,p.target)))*1.15||1,pw=W-L-R,ph=H-T-B;
  const X=i=>L+(n===1?pw/2:i*pw/(n-1)),Y=v=>T+ph-v/maxV*ph;
  const step=maxV>80?20:maxV>40?10:maxV>15?5:maxV>6?2:1;
  for(let v=0;v<=maxV;v+=step)svg.append(s_("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#1c2a33"}),s_("text",{x:L-6,y:Y(v)+4,"text-anchor":"end",fill:"#7f919d","font-size":10},v));
  const idx=series.map((p,i)=>({...p,i}));
  for(const o of ["ornek","cihaz"]){                           // one line per origin: sample and device points are never joined
    const pts=idx.filter(p=>p.origin===o);if(!pts.length)continue;
    const col=o==="cihaz"?"#3fd0a0":"#5ab0ff",path=k=>pts.map((p,j)=>(j?"L":"M")+X(p.i).toFixed(1)+" "+Y(p[k]).toFixed(1)).join(" ");
    svg.append(s_("path",{d:path("target"),fill:"none",stroke:"#7f919d","stroke-width":1.5,"stroke-dasharray":"5 4"}));
    svg.append(s_("path",{d:path("best"),fill:"none",stroke:col,"stroke-width":2.2}));
    for(const p of pts){const c=s_("circle",{cx:X(p.i),cy:Y(p.best),r:o==="cihaz"?5:4,fill:o==="cihaz"?col:"#0d151b",stroke:col,"stroke-width":2});
      c.addEventListener("mousemove",ev=>tip(ev,fmtDay(p.date)+" · "+ORIGIN[o]+" — en iyi "+num(p.best)+" "+unitOf(ex)+", hedef "+num(p.target)+", "+p.met+"/"+p.n+" set hedefte"));
      c.addEventListener("mouseleave",()=>tip());svg.append(c)}
  }
  svg.append(s_("text",{x:L,y:H-6,fill:"#7f919d","font-size":10},fmtDay(series[0].date)),s_("text",{x:W-R,y:H-6,"text-anchor":"end",fill:"#7f919d","font-size":10},fmtDay(series[n-1].date)));
  return svg}
function tip(ev,text){const t=$("tip");if(!ev){t.style.display="none";return}t.textContent=text;t.style.display="block";
  let x=ev.clientX+14;if(x+t.offsetWidth>innerWidth-8)x=ev.clientX-t.offsetWidth-14;t.style.left=x+"px";t.style.top=(ev.clientY+14)+"px"}
function renderProgress(ov){
  const grid=el("div",{class:"pgrid"});
  for(const ex of EXERCISES)grid.append(el("div",{class:"card"},el("div",{class:"chead"},el("h3",{},EXN[ex]),el("span",{class:"muted"},unitOf(ex)==="sn"?"en uzun tutuş (sn)":"setteki tekrar")),
    progressStat(ov,ex),el("div",{class:"chartbox"},progressChart(ov.series[ex],ex))));
  return el("div",{},sampleNote(ov),
    el("div",{class:"legend"},el("span",{},el("i",{class:"o"}),"Örnek geçmiş"),el("span",{},el("i",{class:"c"}),"Cihaz ölçümü"),el("span",{},el("i",{class:"t"}),"Hedef"),el("small",{class:"muted"},"Nokta: o antrenmandaki en iyi set")),grid)}
function exDetail(ex,e){
  const rep=REP.has(ex),t=el("table",{class:"mini"}),hr=el("tr",{},el("th",{},"Set"),el("th",{class:"num"},"Hedef"),el("th",{class:"num"},"Sonuç"),el("th",{},""),el("th",{class:"num"},"Dinlenme"));
  if(rep)hr.append(el("th",{class:"num"},"Tekrar süresi"),el("th",{class:"num"},"Hareket aralığı"),el("th",{class:"num"},"Tutarlılık"),el("th",{class:"num"},"Yarım"));
  else hr.append(el("th",{class:"num"},"Kopma"));
  t.append(el("thead",{},hr));const b=el("tbody");
  for(const x of e.sets){const tr=el("tr",{},el("td",{},x.set),el("td",{class:"num"},num(x.target)),el("td",{class:"num"},num(x.actual)),
      el("td",{},el("span",{class:"mark "+(x.met?"ok":"miss")},x.met?"✓":"altında")),el("td",{class:"num"},x.set===1?"—":num(x.rest_s)+" sn"));
    if(rep)tr.append(el("td",{class:"num"},x.rep_time_s!=null?fmt(x.rep_time_s,2)+" sn":"—"),el("td",{class:"num"},x.rom_cm!=null?fmt(x.rom_cm)+" cm":"—"),
      el("td",{class:"num"},x.consistency!=null?"%"+Math.round(x.consistency):"—"),el("td",{class:"num"},x.half_reps??"—"));
    else tr.append(el("td",{class:"num"},x.hold_breaks??"—"));
    b.append(tr)}
  t.append(b);return el("div",{class:"exd"},el("h4",{},EXN[ex]+" · hedef "+num(e.target)+" "+unitOf(ex)+" · "+e.met+"/"+e.n+" set hedefte"),t)}
function renderSessions(ov,limit=12){
  const box=el("div",{class:"sessions"});
  if(!ov.sessions.length)return el("p",{class:"empty"},"Henüz antrenman kaydı yok.");
  const draw=lim=>{box.replaceChildren();
    ov.sessions.slice(0,lim).forEach((s,k)=>{
      const sum=el("summary",{},el("span",{class:"sdate"},fmtDate(s.date)),el("span",{class:"tag "+(s.origin==="cihaz"?"real":"")},ORIGIN[s.origin]),
        el("span",{class:"sex"},EXERCISES.filter(e=>s.exercises[e]).map(e=>{const x=s.exercises[e];return EXN[e]+" "+x.sets.map(z=>num(z.actual)).join("·")}).join("   ")));
      const d=el("details",{class:"sess"},sum,...EXERCISES.filter(e=>s.exercises[e]).map(e=>exDetail(e,s.exercises[e])));if(k===0)d.open=true;box.append(d)});
    if(ov.sessions.length>lim)box.append(el("button",{class:"btn ghost",type:"button",onclick:null},"Daha eski antrenmanlar ("+(ov.sessions.length-lim)+")"));
    const more=box.querySelector(":scope>button");if(more)more.onclick=()=>draw(ov.sessions.length)};
  draw(limit);return el("div",{},sampleNote(ov),box)}

// ---------------- Sporcular (coach) ----------------
const AV=["#5ab0ff","#ffa857","#3fd0a0","#c792ea"];
let selAthlete=null;
async function loadAthletes(){
  try{const x=await api("/api/athletes");
    if(!selAthlete||!x.athletes.some(a=>a.user_id===selAthlete))selAthlete=x.athletes[0]?.user_id||null;
    $("athleteCards").replaceChildren(...(x.athletes.length?x.athletes.map((a,i)=>athleteCard(a,i,()=>{selAthlete=a.user_id;loadAthletes()})):[el("div",{class:"empty"},"Kayıtlı sporcu yok.")]));
    if(selAthlete)await showAthlete(selAthlete);else $("athleteView").replaceChildren();
  }catch(e){$("athleteView").replaceChildren(el("div",{class:"banner bad"},e.message))}}
function athleteCard(a,i,onclick){
  const b=el("button",{class:"pcard"+(a.user_id===selAthlete?" active":""),type:"button"});b.onclick=onclick;
  const av=el("span",{class:"avatar"},(a.name||a.user_id).split(/\s+/).map(w=>w[0]).join("").slice(0,2).toUpperCase());av.style.background=AV[i%AV.length];
  b.append(av,el("div",{},el("b",{},a.name||a.user_id),el("small",{},a.sessions+" antrenman"+(a.last_date?" · son "+fmtDay(a.last_date):""))));return b}
async function showAthlete(u){
  const ov=await api("/api/athlete?user="+encodeURIComponent(u));
  $("athleteView").replaceChildren(
    el("h2",{class:"sect"},(ov.name||ov.user)+" · Gelişim"),renderProgress(ov),
    el("h2",{class:"sect"},"Antrenman geçmişi"),renderSessions(ov,8))}

// ---------------- Antrenman Programları (coach) ----------------
let progUser=null,progData=null,draft=null;
async function loadProgramsPage(){
  try{const x=await api("/api/athletes");
    if(!progUser||!x.athletes.some(a=>a.user_id===progUser))progUser=x.athletes[0]?.user_id||null;
    const views=await Promise.all(x.athletes.map(a=>api("/api/programs?user="+encodeURIComponent(a.user_id))));
    $("progTabs").replaceChildren(...x.athletes.map((a,k)=>{const b=el("button",{type:"button",class:"tab"+(a.user_id===progUser?" active":"")},a.name||a.user_id,
      views[k].proposal?el("span",{class:"badge"},"yeni öneri"):null);b.onclick=()=>{progUser=a.user_id;draft=null;loadProgramsPage()};return b}));
    progData=views[x.athletes.findIndex(a=>a.user_id===progUser)]||null;renderPrograms();
  }catch(e){$("programView").replaceChildren(el("div",{class:"banner bad"},e.message))}}
async function pollPrograms(){   // refresh delivery state without touching a proposal the coach is editing
  if(!progUser||document.visibilityState!=="visible")return;
  try{const v=await api("/api/programs?user="+encodeURIComponent(progUser));
    const changed=(v.proposal?.id||0)!==(progData?.proposal?.id||0);progData=v;
    if(changed)return loadProgramsPage();
    const box=$("activeBox");if(box)box.replaceChildren(activeCard(v.active,true))}catch(e){}}
function programMeta(p){
  const g=p.basis?.group;
  return g==="ornek"?"Örnek geçmişe dayanır (yerel demo). Cihazdaki ilk antrenmandan sonra öneriler cihaz ölçümlerine göre hazırlanır.":
    "Sporcunun cihazda kaydedilen son antrenmanına dayanır."}
function delivery(p){
  if(!p)return null;
  if(p.delivered_at)return el("span",{class:"chip ok"},"Cihaza yüklendi · İstasyon "+(p.delivered_station??"?")+" · "+fmtDate(p.delivered_at));
  return el("span",{class:"chip rest"},"Sporcunun bir sonraki RFID girişinde cihaza yüklenecek")}
function rxTable(p,{edit=false,reasons=true}={}){
  const rx=edit?draft:p.prescription||{},B=p.basis?.exercises||{};
  const t=el("table",{class:"prog"}),hr=el("tr",{},el("th",{},"Hareket"),el("th",{class:"num"},"Set"),el("th",{class:"num"},"Hedef"),el("th",{class:"num"},"Dinlenme"));
  if(edit)hr.append(el("th",{},"Önceki program"));if(reasons)hr.append(el("th",{},"Neden?"));
  t.append(el("thead",{},hr));const b=el("tbody");
  for(const ex of EXERCISES){const v=rx[ex];if(!v)continue;const u=unitOf(ex),bs=B[ex]||{};
    const cell=(k,min,max,step,suffix)=>{if(!edit)return el("td",{class:"num"},num(v[k])+(suffix?" "+suffix:""));
      const i=el("input",{type:"number",min,max,step,value:v[k],class:"n","aria-label":EXN[ex]+" "+k});
      i.oninput=()=>{draft[ex][k]=i.value===""?"":Number(i.value);draft.dirty=true;validate()};
      const ai=bs.after?.[k],td=el("td",{class:"num"},i,el("small",{class:"unit"},suffix));if(ai!=null&&ai!==v[k])td.classList.add("edited");return td};
    const tr=el("tr",{},el("td",{},el("b",{},EXN[ex])),cell("sets",1,8,1,""),cell("target",1,REP.has(ex)?100:600,REP.has(ex)?1:5,u),cell("rest_s",0,600,15,"sn"));
    if(edit){const bf=bs.before;tr.append(el("td",{class:"muted"},bf?bf.sets+" × "+num(bf.target)+" "+u+" · "+num(bf.rest_s)+" sn":"—"))}
    if(reasons)tr.append(el("td",{class:"why"},bs.reason||"—",bs.method?el("small",{},bs.method):null));
    b.append(tr)}
  t.append(b);return el("div",{class:"tablewrap"},t)}
function validate(){
  const msg=[],btn=$("approveBtn");
  for(const ex of EXERCISES){const v=draft[ex];if(!v)continue;
    if(!Number.isInteger(v.sets)||v.sets<1||v.sets>8)msg.push(EXN[ex]+": set 1–8 arası tam sayı olmalı");
    const max=REP.has(ex)?100:600;if(!(v.target>=1&&v.target<=max))msg.push(EXN[ex]+": hedef 1–"+max+" arası olmalı");
    if(REP.has(ex)&&!Number.isInteger(v.target))msg.push(EXN[ex]+": tekrar hedefi tam sayı olmalı");
    if(!(v.rest_s>=0&&v.rest_s<=600))msg.push(EXN[ex]+": dinlenme 0–600 sn olmalı")}
  $("draftMsg").textContent=msg.join(" · ");if(btn)btn.disabled=msg.length>0;return !msg.length}
function activeCard(p,coach){
  if(!p)return el("div",{class:"card"},el("h3",{},"Gönderilmiş program"),el("p",{class:"muted"},"Henüz onaylanmış program yok."));
  const by=p.approved_by==="ornek-kurulum"?"Başlangıç programı (örnek geçmişten hazırlandı)":"Onaylayan: "+(p.approved_by||"antrenör");
  return el("div",{class:"card"},el("div",{class:"chead"},el("h3",{},coach?"Gönderilmiş program":"Güncel programım"),delivery(p)),
    el("p",{class:"muted"},by+" · "+fmtDate(p.approved_at)+(p.basis?.coach_edited?.length?" · antrenör düzenledi: "+p.basis.coach_edited.map(e=>EXN[e]).join(", "):"")),
    rxTable(p,{reasons:true}))}
function renderPrograms(){
  const v=progData,box=$("programView");if(!v){box.replaceChildren(el("p",{class:"empty"},"Kayıtlı sporcu yok."));return}
  const p=v.proposal,parts=[];
  if(p){
    if(!draft||draft.pid!==p.id){draft={pid:p.id};for(const[ex,r]of Object.entries(p.prescription||{}))draft[ex]={...r}}
    const card=el("div",{class:"card proposal"},
      el("div",{class:"chead"},el("h3",{},"AI önerisi · onay bekliyor"),el("span",{class:"muted"},fmtDate(p.created_at))),
      p.summary?el("p",{},p.summary):null,el("p",{class:"muted"},programMeta(p)+" Sporcu hedefi geçebilir; set, cihazda SW ile bitirilir."),
      rxTable(p,{edit:true}),el("p",{id:"draftMsg",class:"err"}),
      el("div",{class:"row"},el("button",{class:"btn",id:"approveBtn",type:"button"},"Onayla ve gönder"),
        el("button",{class:"btn ghost",id:"resetBtn",type:"button"},"AI önerisine dön"),el("button",{class:"btn ghost danger",id:"rejectBtn",type:"button"},"Reddet"),
        el("span",{id:"progMsg",class:"muted",role:"status"})));
    parts.push(card);
  }else parts.push(el("div",{class:"card"},el("div",{class:"chead"},el("h3",{},"AI önerisi"),el("button",{class:"btn ghost",id:"suggestBtn",type:"button"},"Yeni öneri hazırla")),
    el("p",{class:"muted"},"Bekleyen öneri yok. Sporcu cihazda antrenmanı bitirip kartını tekrar okuttuğunda yeni öneri otomatik hazırlanır."),el("span",{id:"progMsg",class:"muted",role:"status"})));
  parts.push(el("div",{id:"activeBox"},activeCard(v.active,true)));
  if(v.history.length)parts.push(el("details",{class:"card"},el("summary",{},"Önceki programlar ("+v.history.length+")"),
    ...v.history.map(h=>el("div",{class:"hist"},el("p",{class:"muted"},fmtDate(h.approved_at)+" · "+(h.approved_by==="ornek-kurulum"?"başlangıç programı":"onaylayan "+h.approved_by)),rxTable(h,{reasons:false})))));
  box.replaceChildren(...parts);
  const msg=t=>{$("progMsg").textContent=t};
  if(p){validate();
    $("approveBtn").onclick=async()=>{if(!validate())return;const plan={};for(const ex of EXERCISES)if(draft[ex])plan[ex]={sets:draft[ex].sets,target:draft[ex].target,rest_s:draft[ex].rest_s};
      $("approveBtn").disabled=true;try{await api("/api/programs/approve",{program_id:p.id,exercises:plan});draft=null;await loadProgramsPage();
        $("progMsg").textContent="Onaylandı. Program, sporcunun bir sonraki RFID girişinde cihaza yüklenecek."}catch(e){msg(e.message);$("approveBtn").disabled=false}};
    $("resetBtn").onclick=()=>{draft=null;renderPrograms()};
    $("rejectBtn").onclick=async()=>{if(!confirm("Bu AI önerisi reddedilsin mi? Gönderilmiş program değişmez."))return;
      try{await api("/api/programs/reject",{program_id:p.id});draft=null;await loadProgramsPage()}catch(e){msg(e.message)}};
  }else $("suggestBtn").onclick=async()=>{try{await api("/api/programs/suggest",{user:progUser});await loadProgramsPage()}catch(e){msg(e.message)}};
}

// ---------------- athlete pages ----------------
async function loadMyProgram(){
  try{const v=await api("/api/programs");
    const p=v.active;
    $("myProgram").replaceChildren(activeCard(p,false),
      el("div",{class:"card"},el("h3",{},"Cihazda nasıl çalışır?"),el("ol",{class:"steps"},
        el("li",{},"Kartınızı okutun, ekranda HEDEF'i seçin."),el("li",{},"Hareketi seçin; SW ile seti başlatın."),
        el("li",{},"Hedefe ulaşınca devam edebilirsiniz: set kendiliğinden bitmez. Bitirmek için SW'ye basın, set kaydedilir."),
        el("li",{},"Bitirince kartınızı tekrar okutun: antrenman kaydedilir, antrenörünüze yeni öneri hazırlanır."))))
  }catch(e){$("myProgram").replaceChildren(el("div",{class:"banner bad"},e.message))}}
function renderMyLive(sts){
  if(page!=="program")return;
  const mine=sts.find(L=>L.user_id===auth.user_id);
  if(!mine){$("myLive").replaceChildren(el("div",{class:"banner"},"Cihazda açık oturumunuz yok. Antrenmana başlamak için RFID kartınızı okutun."));return}
  const ex=mine.exercise,run=mine.state==="RUN";
  $("myLive").replaceChildren(el("div",{class:"banner ok"},"İstasyon "+mine.station_id+"'de oturumunuz açık"+(ex?" · "+EXN[ex]:"")+
    (mine.set_total?" · SET "+Math.min(mine.set_no||1,mine.set_total)+"/"+mine.set_total:"")+
    (run?" · "+(REP.has(ex)?(mine.reps??0)+"/"+num(mine.target)+" tekrar":fmt(mine.hold_longest||0)+"/"+num(mine.target)+" sn"):"")+
    " · bu antrenmanda "+(mine.session_sets||[]).length+" set kaydedildi"))}
let myOv=null;
async function loadMine(){
  try{myOv=await api("/api/athlete");
    if(page==="history")$("myHistory").replaceChildren(renderSessions(myOv));
    if(page==="progress")$("myProgress").replaceChildren(renderProgress(myOv));
  }catch(e){$(page==="history"?"myHistory":"myProgress").replaceChildren(el("div",{class:"banner bad"},e.message))}}

// ---------------- start & auth ----------------
function stopTimers(){timers.forEach(clearInterval);timers=[]}
function enterApp(me){
  auth=me;$("loginScreen").hidden=true;document.querySelector(".app").hidden=false;
  document.body.classList.toggle("role-coach",!isAthlete());document.body.classList.toggle("role-athlete",isAthlete());
  document.body.classList.toggle("remote",!me.local);
  $("authUser").textContent=(me.name||me.user_id||"Yerel")+" · "+(isAthlete()?"Sporcu":"Antrenör");
  $("roleLbl").textContent=isAthlete()?"Sporcu paneli":"Antrenör paneli";
  progUser=selAthlete=null;draft=null;
  route();stopTimers();pollLive();
  if(isAthlete())timers.push(setInterval(pollLive,1000),setInterval(()=>{if(page==="program")loadMyProgram()},6000));
  else timers.push(setInterval(pollLive,250),setInterval(()=>{if(page==="programs")pollPrograms()},3000));
}
$("loginForm").onsubmit=async ev=>{
  ev.preventDefault();$("loginErr").hidden=true;$("loginBtn").disabled=true;
  try{const x=await api("/api/login",{user_id:$("loginUser").value.trim(),password:$("loginPass").value});
    $("loginPass").value="";enterApp({authenticated:true,user_id:x.user_id,role:x.role,name:x.name,local:auth.local})}
  catch(e){$("loginErr").textContent=e.message;$("loginErr").hidden=false}
  finally{$("loginBtn").disabled=false}};
$("logoutBtn").onclick=async()=>{
  try{await api("/api/logout",{})}catch(e){}
  stopTimers();auth={authenticated:false,user_id:null,role:null,name:null,local:auth.local};
  document.body.classList.remove("role-coach","role-athlete");document.querySelector(".app").hidden=true;$("loginScreen").hidden=false;$("loginUser").focus()};
(async()=>{
  try{const me=await api("/api/me");auth=me;if(me.authenticated)enterApp(me);else{$("loginScreen").hidden=false;document.querySelector(".app").hidden=true}}
  catch(e){$("loginScreen").hidden=false;document.querySelector(".app").hidden=true}
  requestAnimationFrame(frame);
})();
