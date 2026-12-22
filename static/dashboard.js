// ClimbTrack coach dashboard: four pages (Live Training, Athletes, AI Coach, Model Lab). Plain ES modules, no framework.
// Real values come only from the local API. Demo mode values come from demo.js (browser only, never sent to the server).
import {Figure} from "./figure.js";
import {VirtualAthlete} from "./demo.js";
import {initPlans,loadPlansPage,loadCapacity,pollPlans,resetPlans} from "./plans.js";
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard",pullup:"Barfiks (eski kayıt)"};
const EXERCISES=["pushup","squat","plank","hang"];
const REP=new Set(["pushup","squat","pullup"]);
const unitOf=ex=>REP.has(ex)?" tekrar":" sn";
const STCOL=["#5ab0ff","#ffa857"],SIMCOL="#f3c46b";
const SRCN={synthetic:"Sentetik",bench:"Masaüstü test",sensor:"Gerçek sensör",manual:"Gerçek manuel",real:"Gerçek"};
const FEAT={target:"Aday hedef",rest_before_s:"Setten önceki dinlenme",set_index:"Seanstaki set sırası",previous_actual:"Bir önceki set sonucu",
            mean_last3:"Son 3 set ortalaması",success_last3:"Son 3 set başarı oranı"};
async function api(path,body){const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});const x=await r.json();if(!r.ok)throw Error(trErr(x.error||"İstek başarısız"));return x}
function trErr(m){
  if(m.startsWith("Model not trained"))return "Bu egzersiz için eğitilmiş model yok: sonuç üretilmez. Model Lab'da modeli eğitin (gerçek model için yeterli gerçek veri gerekir).";
  if(m==="No history for user")return "Bu sporcunun bu egzersizde geçmiş kaydı yok.";
  return m;
}
function el(tag,attrs={},text){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const NS="http://www.w3.org/2000/svg";function s_(tag,a={},text){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const fmt=(v,d=1)=>v==null||Number.isNaN(Number(v))?"—":Number(v).toFixed(d);
const pct=v=>v==null?"—":(v*100).toFixed(0)+"%";
const fmtDate=s=>s?new Date(s).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"}):"—";
const exOpts=(id,suffix=true)=>$(id).replaceChildren(...EXERCISES.map(k=>el("option",{value:k},EXN[k]+(suffix?(REP.has(k)?" (tekrar)":" (sn)"):""))));
for(const id of ["cExercise","hExercise","exercise"])exOpts(id);
exOpts("demoExA",false);exOpts("demoExB",false);$("demoExB").value="plank";
setInterval(()=>{$("clock").textContent=new Date().toLocaleTimeString("tr-TR")},1000);

// ---------------- Routing ----------------
const PAGES=["live","athletes","coach","plans","lab"];let page="live";
let auth={authenticated:false,user_id:null,role:null,name:null,local:true};
let timers=[];
const isCoach=()=>auth.role!=="athlete";
const isAthlete=()=>auth.role==="athlete";
initPlans({api,getAuth:()=>auth,isCoach,isAthlete});
function route(){
  let req=PAGES.includes(location.hash.slice(1))?location.hash.slice(1):"live";
  if(isAthlete()&&req==="lab"){req="athletes";location.hash="athletes";}
  page=req;
  for(const p of PAGES)$("page-"+p).hidden=p!==page;
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.dataset.page===page));
  requestAnimationFrame(()=>{if(page==="live")stations.forEach(s=>s.fig.resize());if(page==="athletes")replay.fig.resize()});
  if(!auth.authenticated)return;
  if(page==="coach")loadCoach();if(page==="plans")loadPlansPage();if(page==="lab"&&isCoach())loadLab();
}
window.addEventListener("hashchange",route);

// ---------------- Live stations ----------------
const DELAY=450;             // ms: play samples slightly behind real time so motion is smooth (data arrives 5x/s)
const stations=[1,2].map(i=>{
  const node=$("stationTpl").content.firstElementChild.cloneNode(true);node.classList.add("st"+i);$("stations").append(node);
  const q=c=>node.querySelector("."+c);q("sname").textContent="İstasyon "+i;
  return {i,node,q,fig:new Figure(q("fig"),{accent:STCOL[i-1]}),buf:[],offset:null,boot:null,live:{},real:{},lastSetText:""};
});
// demo: two virtual athletes, one per station panel
const demo={on:false,paused:false,ath:[new VirtualAthlete("SIM-A","Sanal Sporcu A","pushup",11),new VirtualAthlete("SIM-B","Sanal Sporcu B","plank",29)]};
function setDemo(on){
  demo.on=on;demo.paused=false;$("demoBar").hidden=!on;$("demoPause").textContent="Duraklat";
  $("demoToggle").lastElementChild.textContent=on?"Demo çalışıyor":"Demo modunu başlat";$("demoToggle").disabled=on;
  stations.forEach((s,k)=>{s.node.classList.toggle("sim",on);s.q("simtag").hidden=!on;
    s.fig.mJersey.color.set(on?SIMCOL:STCOL[k]);s.fig.accent.set(on?SIMCOL:STCOL[k]);
    if(on){demo.ath[k].setExercise($(k?"demoExB":"demoExA").value);demo.ath[k].start()}else{demo.ath[k].stop();s.live=s.real;stationText(s)}});
}
$("demoToggle").onclick=()=>setDemo(true);
$("demoStop").onclick=()=>setDemo(false);
$("demoPause").onclick=()=>{demo.paused=!demo.paused;$("demoPause").textContent=demo.paused?"Devam et":"Duraklat"};
$("demoExA").onchange=()=>{demo.ath[0].setExercise($("demoExA").value);if(demo.on)demo.ath[0].start()};
$("demoExB").onchange=()=>{demo.ath[1].setExercise($("demoExB").value);if(demo.on)demo.ath[1].start()};

let lastSampleId=0;
function stationText(s){
  const L=s.live,q=s.q,ex=L.exercise||"pushup",run=L.state==="RUN",sim=!!L.simulated;
  q("user").textContent=L.user_id?(L.user_name||L.name||L.user_id)+(sim?"":" · "+L.user_id):"Kart bekleniyor";
  q("ex").textContent=EXN[ex]||ex;
  const st=q("state");
  if(!L.connected&&!sim){st.textContent="Bağlantı yok";st.className="state chip bad"}
  else if(run){st.textContent=L.armed?"Set sürüyor":"Başlangıç pozisyonu";st.className="state chip run"}
  else if(L.state==="REST"){st.textContent="Dinlenme";st.className="state chip rest"}
  else{st.textContent=L.user_id?"Hazır":"Boş";st.className="state chip"}
  const ok=sim||(L.connected&&L.sensor_ok);
  q("dist").textContent=ok&&L.distance!=null?fmt(L.distance)+" cm"+(sim?" · simülasyon":""):"";
  if(REP.has(ex)){q("countLbl").textContent="Tekrar";q("count").textContent=run?String(L.reps??0):"—";q("countSub").textContent=run&&L.half_reps?"+ "+L.half_reps+" yarım":""}
  else{q("countLbl").textContent="Pozisyonda · sn";q("count").textContent=run?fmt(L.hang||0):"—";q("countSub").textContent=run?"en uzun "+fmt(L.hold_longest||0)+" sn":""}
  q("target").textContent=L.target!=null?fmt(L.target,0):"—";q("targetLbl").textContent="Hedef ·"+unitOf(ex);
  const prog=run&&L.target?(REP.has(ex)?L.reps:(L.hold_longest||0))/L.target:0;q("bar").firstChild.style.width=Math.min(100,prog*100)+"%";
  q("elapsed").textContent=run&&L.elapsed!=null?fmt(L.elapsed):"—";
  const resting=L.state==="REST"&&L.rest!=null;
  q("rest").textContent=resting?Math.floor(L.rest)+" / "+fmt(L.rest_plan,0):L.rest_plan!=null?"– / "+fmt(L.rest_plan,0):"—";
  q("rbar").firstChild.style.width=resting&&L.rest_plan?Math.min(100,L.rest/L.rest_plan*100)+"%":"0%";
  const ov=q("overlay");
  if(sim)ov.classList.remove("on");
  else if(!L.connected){ov.textContent=L.updated_at?"Bağlantı yok · model durduruldu":"Bu istasyondan veri gelmedi · demo modunu deneyebilirsiniz";ov.classList.add("on")}
  else if(!L.sensor_ok){ov.textContent="Sensör yanıtı yok · model durduruldu";ov.classList.add("on")}
  else ov.classList.remove("on");
  if(sim){const ls=demo.ath[s.i-1].lastSet;q("lastSet").textContent=ls?"Son simüle set: "+(EXN[ls.exercise])+" · "+ls.actual+"/"+ls.target+unitOf(ls.exercise)+" (kaydedilmez)":""}
  else q("lastSet").textContent=s.lastSetText;
}
function linkText(s){   // hardware connection strip: ALWAYS the real stations, also while the demo runs
  const L=s.real,node=document.querySelector(`.link[data-st="${s.i}"]`),t=node.querySelector(".ltext");
  node.classList.remove("on","warn","off");
  node.querySelector(".lrate").textContent=L.connected?fmt(L.rate_hz,1):"—";
  const ch=(L.channel||"").toUpperCase()||"?",src=L.source?" · "+(L.source==="bench"?"masaüstü test":"gerçek sensör"):"";
  if(!L.updated_at){t.textContent="Veri gelmedi · ESP32 / köprü bağlı değil";return}
  if(L.connected&&L.sensor_ok){node.classList.add("on");t.textContent="Bağlı · "+ch+src+" · "+fmt(L.age_s,1)+" sn önce"}
  else if(L.connected){node.classList.add("warn");t.textContent="Bağlı · "+ch+" · sensör yanıtı yok (kablo / bölücü?)"}
  else{node.classList.add("off");t.textContent=(L.status==="DISCONNECTED"?"USB köprüsü kapalı":"Veri akışı kesildi")+" · son veri "+(L.age_s!=null?fmtAge(L.age_s):"—")}
}
const fmtAge=a=>a<90?Math.round(a)+" sn önce":a<5400?Math.round(a/60)+" dk önce":Math.round(a/3600)+" sa önce";
async function pollLive(){
  try{
    const x=await api("/api/live?after="+lastSampleId);const now=performance.now();
    for(const L of x.stations){const s=stations[L.station_id-1];s.real=L;linkText(s);if(!demo.on){s.live=L;stationText(s)}}
    const ath=isAthlete();
    let anyMine=false;
    for(const s of stations){
      const mine=ath&&s.real.user_id===auth.user_id;
      if(mine)anyMine=true;
      const show=!ath||mine;
      s.node.hidden=!show;
      const lnode=document.querySelector(`.link[data-st="${s.i}"]`);
      if(lnode)lnode.hidden=!show;
    }
    $("athLiveNote").hidden=!ath||anyMine;
    const racing=!ath&&!demo.on&&stations.every(s=>s.real.connected&&s.real.state==="RUN");
    $("vsBanner").hidden=!racing;
    if(racing){
      const n1=stations[0].real.user_name||stations[0].real.name||stations[0].real.user_id||"İst.1";
      const n2=stations[1].real.user_name||stations[1].real.name||stations[1].real.user_id||"İst.2";
      $("vsText").textContent=n1+" ("+(EXN[stations[0].real.exercise]||"")+") vs "+n2+" ("+(EXN[stations[1].real.exercise]||"")+")";
    }
    for(const p of x.samples){
      lastSampleId=Math.max(lastSampleId,p.id);const s=stations[p.station_id-1];if(!s)continue;
      if(s.boot!==p.boot){s.boot=p.boot;s.buf=[];s.offset=null}
      s.buf.push({t:p.device_ms,d:p.distance});
    }
    for(const s of stations){
      s.buf.sort((a,b)=>a.t-b.t);const last=s.buf[s.buf.length-1];
      if(last){const off=now-last.t;s.offset=s.offset==null||Math.abs(off-s.offset)>2000?off:Math.min(s.offset*0.9+off*0.1,off);}
      if(last)s.buf=s.buf.filter(b=>b.t>last.t-25000);
    }
  }catch(e){for(const s of stations){s.real={...s.real,connected:false};linkText(s);if(!demo.on){s.live=s.real;stationText(s)}}}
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
  const dt=Math.max(0,Math.min(.1,(now-lastFrame)/1000));lastFrame=Math.max(lastFrame,now);   // rAF time can be < performance.now() at start
  if(demo.on&&!demo.paused)demo.ath.forEach(a=>a.step(dt));
  for(const s of stations){
    let d,ok,buf,tEnd,L;
    if(demo.on){const a=demo.ath[s.i-1];L=s.live=a.live();d=a.d;ok=true;buf=a.buf;tEnd=a.clock*1000;}
    else{L=s.live;ok=L.connected&&L.sensor_ok;d=ok&&s.offset!=null?valueAt(s.buf,now-s.offset-DELAY):null;buf=s.buf;tEnd=s.offset==null?0:now-s.offset-DELAY}
    if(page!=="live")continue;
    s.fig.setMeasurement(L.exercise||"pushup",d,[L.cal_a,L.cal_b],ok&&d!=null);
    s.fig.frame(dt);s.q("phase").textContent=ok?phaseText(L,d):"";
    drawSpark(s.q("spark"),buf,tEnd,[L.cal_a,L.cal_b],demo.on?SIMCOL:STCOL[s.i-1]);
  }
  if(replay.data&&page==="athletes")replayFrame(dt);
  requestAnimationFrame(frame);
}
setInterval(()=>{if(demo.on)stations.forEach(stationText)},200);
window.addEventListener("resize",()=>{for(const s of stations)s.fig.resize();replay.fig.resize()});

// ---------------- Records / status ----------------
async function refresh(){
  try{const x=await api("/api/status?source="+$("source").value);document.body.classList.toggle("remote",!x.local);$("viewMode").textContent=x.local?"Yerel · tam yetki":"Uzaktan · salt okunur";
    $("counts").textContent="Masaüstü "+(x.counts.bench||0)+" · Gerçek "+((x.counts.sensor||0)+(x.counts.manual||0))+" · Sentetik "+(x.counts.synthetic||0)+" set";
    const f=$("stFilter").value,rows=x.rows.filter(r=>!f||String(r.station_id)===f);
    $("records").replaceChildren(...(rows.length?rows.map(r=>{const m=r.metrics?JSON.parse(r.metrics):{},tr=el("tr");const rep=REP.has(r.exercise);
      for(const v of [fmtDate(r.recorded_at),r.station_id??"—",r.user_id,r.session_id,r.set_index,EXN[r.exercise]||r.exercise,r.target,r.actual,rep?m.half_reps??"—":"—",
        rep&&m.rep_time_mean_s?fmt(m.rep_time_mean_s,2)+" sn":"—",rep&&m.tempo_rpm?fmt(m.tempo_rpm,0)+"/dk":"—",rep&&m.rom_mean_cm?fmt(m.rom_mean_cm)+" cm":(m.hold_breaks!=null&&!rep?m.hold_breaks+" kopma":"—"),
        m.consistency!=null?fmt(m.consistency,0):"—",fmt(r.rest_before_s,0)+(r.rest_measured===0?"*":""),SRCN[r.source]||r.source])tr.append(el("td",{},v));return tr}):[(()=>{const tr=el("tr");tr.append(el("td",{colspan:15,class:"muted"},"Bu kaynakta kayıt yok."));return tr})()]));
    // last real set per station (live page): from the source the station currently sends, never synthetic
    const liveSrc=stations.find(s=>s.real.source)?.real.source||"bench";
    const lr=liveSrc===$("source").value?x.rows:(await api("/api/status?source="+liveSrc)).rows;
    for(const s of stations){const last=lr.find(r=>r.station_id===s.i);
      s.lastSetText=last?"Son set: "+last.user_id+" · "+(EXN[last.exercise]||last.exercise)+" · "+last.actual+"/"+last.target+unitOf(last.exercise)+" · "+fmtDate(last.recorded_at):"";
      if(!demo.on)s.q("lastSet").textContent=s.lastSetText}
    const l=x.live||{};$("lastCard").textContent="Son okunan kart (İst.1): "+(l.rfid_uid?l.rfid_uid+(l.user_id?" → "+l.user_id:""):"—");
  }catch(e){$("counts").textContent=e.message}}
async function loadUsers(){if(isAthlete())return;try{const x=await api("/api/users");$("users").replaceChildren(...x.users.map(u=>{const tr=el("tr");for(const v of [u.user_id,u.name||"—",u.rfid_uid||"—",u.sets])tr.append(el("td",{},v));return tr}))}catch(e){$("cardMsg").textContent=e.message}}
$("saveCard").onclick=async()=>{try{const body={rfid_uid:$("cardUid").value,user_id:$("cardUser").value,name:$("cardName").value};if($("cardPass").value)body.password=$("cardPass").value;const x=await api("/api/users",body);$("cardMsg").textContent="Kaydedildi: "+x.user.rfid_uid+" → "+x.user.user_id+". Kartı tekrar okutun.";$("cardUid").value="";$("cardPass").value="";loadUsers()}catch(e){$("cardMsg").textContent=e.message}};
$("source").onchange=refresh;$("stFilter").onchange=refresh;

// ---------------- Charts ----------------
function axes(svg,W,H,L,R,T,B,maxV,xLabel,yLabel){
  const ph=H-T-B,step=maxV>200?50:maxV>80?20:maxV>40?10:maxV>15?5:maxV>6?2:1,Y=v=>T+ph-v/maxV*ph;
  for(let v=0;v<=maxV;v+=step)svg.append(s_("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#1c2a33"}),s_("text",{x:L-8,y:Y(v)+4,"text-anchor":"end",fill:"#7f919d","font-size":11},v));
  svg.append(s_("text",{x:L,y:H-6,fill:"#7f919d","font-size":11},xLabel),s_("text",{x:W-R,y:H-6,"text-anchor":"end",fill:"#7f919d","font-size":11},yLabel));return Y;
}
function emptyChart(svg,msg,W=720,H=260){svg.replaceChildren(s_("text",{x:W/2,y:H/2,"text-anchor":"middle",fill:"#7f919d","font-size":14},msg))}
const SRC_NOTE={synthetic:"Sentetik demo verisi · gerçek sporcu kaydı değildir",real:"Gerçek kayıtlar · doğrulanmış sensör ve manuel girişler",bench:"Masaüstü sensör testi · el/karton ile simülasyon, sporcu verisi değildir"};
const AV=["#5ab0ff","#ffa857","#3fd0a0","#c792ea","#f3c46b","#ff8a9a"];
async function loadHistUsers(){const src=$("hSource").value,prev=$("hUser").value;$("histBadge").textContent=SRC_NOTE[src];
  try{const x=await api("/api/history/users?source="+src);
    $("hUser").replaceChildren(...x.users.map(u=>el("option",{value:u.user_id},u.user_id)));
    if(isAthlete()&&x.users.some(u=>u.user_id===auth.user_id))$("hUser").value=auth.user_id;
    else if(x.users.some(u=>u.user_id===prev))$("hUser").value=prev;
    $("profiles").replaceChildren(...(x.users.length?x.users.map((u,i)=>{const b=el("button",{class:"pcard","data-u":u.user_id,type:"button"});
      const av=el("span",{class:"avatar"},(u.name?u.name.split(/\s+/).map(w=>w[0]).join("").slice(0,2):u.user_id.slice(-3)).toUpperCase());av.style.background=AV[i%AV.length];
      const t=el("div");t.append(el("b",{},u.name||u.user_id),el("small",{},u.user_id+" · "+u.sets+" set"));b.append(av,t);
      b.onclick=()=>{$("hUser").value=u.user_id;loadHistory()};return b}):[el("div",{class:"empty"},"Bu veri kaynağında sporcu kaydı yok.")]));
    await loadHistory()}catch(e){$("userCard").textContent=e.message}}
async function loadHistory(){const u=$("hUser").value,svg=$("chart");
  document.querySelectorAll(".pcard").forEach(b=>b.classList.toggle("active",b.dataset.u===u));
  if(!u){$("userCard").textContent="Bu kaynakta sporcu kaydı yok.";emptyChart(svg,"Bu veri kaynağında kayıt yok");return}
  try{const x=await api("/api/history?source="+$("hSource").value+"&exercise="+$("hExercise").value+"&user="+encodeURIComponent(u));
    const c=$("userCard");c.replaceChildren(el("strong",{},(x.name||"Sporcu")+" · "+x.user));const dl=el("dl"),unit=unitOf(x.exercise),S=x.summary,se=S[x.exercise];
    [["Toplam set",S.all.sets],["Seans",S.all.sessions??0],...EXERCISES.map(e=>[EXN[e]+" seti",S[e].sets]),
     [EXN[x.exercise]+" başarı oranı",se.sets?pct(se.success_rate):"—"],[EXN[x.exercise]+" ortalama",se.sets?se.mean_actual+unit:"—"],[EXN[x.exercise]+" en iyi",se.sets?se.best_actual+unit:"—"],
     ["İlk kayıt",fmtDate(x.first_recorded)],["Son kayıt",fmtDate(x.last_recorded)]].forEach(([k,v])=>dl.append(el("dt",{},k),el("dd",{},v)));c.append(dl);drawChart(x.sets,unit)}catch(e){$("userCard").textContent=e.message}}
function drawChart(sets,unit){const svg=$("chart");svg.replaceChildren();if(!sets.length)return emptyChart(svg,"Bu egzersiz için kayıt yok");
  const W=720,H=260,L=44,R=12,T=12,B=34,pw=W-L-R,ph=H-T-B,n=sets.length,maxV=Math.max(...sets.map(r=>Math.max(r.actual,r.target)))*1.1||1;
  const X=i=>L+(n===1?pw/2:i*pw/(n-1)),Y=axes(svg,W,H,L,R,T,B,maxV,"Set sırası (eski → yeni)",unit.trim());
  sets.forEach((r,i)=>{if(i&&r.session_id!==sets[i-1].session_id){const xx=(X(i)+X(i-1))/2;svg.append(s_("line",{x1:xx,x2:xx,y1:T,y2:T+ph,stroke:"#26343e","stroke-dasharray":"2 4"}))}});
  const path=k=>sets.map((r,i)=>(i?"L":"M")+X(i).toFixed(1)+" "+Y(r[k]).toFixed(1)).join(" ");
  svg.append(s_("path",{d:path("actual")+` L${X(n-1)} ${Y(0)} L${X(0)} ${Y(0)} Z`,fill:"rgba(90,176,255,.08)"}));
  svg.append(s_("path",{d:path("target"),fill:"none",stroke:"#7f919d","stroke-width":2,"stroke-dasharray":"6 4"}),s_("path",{d:path("actual"),fill:"none",stroke:"#5ab0ff","stroke-width":2.2}));
  const tip=$("tip"),box=svg.parentNode;
  sets.forEach((r,i)=>{const ok=r.actual>=r.target;svg.append(s_("circle",{cx:X(i),cy:Y(r.actual),r:4.5,fill:ok?"#5ab0ff":"#0d151b",stroke:ok?"#0d151b":"#5ab0ff","stroke-width":2}));
    const hit=s_("rect",{x:X(i)-Math.max(pw/n/2,6),y:T,width:Math.max(pw/n,12),height:ph,fill:"transparent"});
    hit.addEventListener("mousemove",ev=>{tip.style.display="block";tip.textContent=r.session_id+" · set "+r.set_index+(r.station_id?" · ist."+r.station_id:"")+" — hedef "+r.target+unit+", gerçekleşen "+r.actual+unit+(ok?" ✓":" ✗")+", dinlenme "+r.rest_before_s+" sn";
      const b=box.getBoundingClientRect();let lx=ev.clientX-b.left+12;if(lx+tip.offsetWidth>b.width)lx=ev.clientX-b.left-tip.offsetWidth-12;tip.style.left=lx+"px";tip.style.top=(ev.clientY-b.top+12)+"px"});
    hit.addEventListener("mouseleave",()=>tip.style.display="none");svg.append(hit)})}
$("hSource").onchange=loadHistUsers;$("hUser").onchange=loadHistory;$("hExercise").onchange=loadHistory;

// ---------------- Comparison ----------------
async function loadCmpUsers(){if(isAthlete())return;const src=$("cSource").value;$("cmpBadge").textContent={synthetic:"SENTETİK",real:"GERÇEK",bench:"MASAÜSTÜ TEST"}[src];$("cmpBadge").className="tag "+(src==="real"?"real":src==="synthetic"?"":"warn");
  try{const x=await api("/api/history/users?source="+src),opts=()=>x.users.map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:"")));
    const a=$("cA").value,b=$("cB").value;$("cA").replaceChildren(...opts());$("cB").replaceChildren(...opts());
    if(x.users.some(u=>u.user_id===a))$("cA").value=a;if(x.users.length>1)$("cB").value=x.users.some(u=>u.user_id===b)&&b!==$("cA").value?b:x.users[1].user_id;await loadCompare()}catch(e){$("cmpTable").textContent=e.message}}
async function loadCompare(){const users=[...new Set([$("cA").value,$("cB").value].filter(Boolean))],svg=$("cmpChart");
  if(!users.length){$("cmpTable").textContent="Bu kaynakta sporcu yok.";return emptyChart(svg,"Kayıt yok")}
  try{const x=await api("/api/compare?source="+$("cSource").value+"&exercise="+$("cExercise").value+"&users="+users.join(","));const unit=unitOf(x.exercise);
    const t=el("table"),hr=el("tr");["",...x.users.map(u=>u.user+(u.name?" · "+u.name:""))].forEach((c,k)=>{const th=el("th",{},c);if(k)th.style.color=STCOL[k-1];hr.append(th)});t.append(hr);
    [["Set","sets",v=>v],["Seans","sessions",v=>v??"—"],["Başarı oranı","success_rate",pct],["Ortalama","mean_actual",v=>v==null?"—":v+unit],["En iyi","best_actual",v=>v==null?"—":v+unit]]
      .forEach(([n,k,f])=>{const tr=el("tr");tr.append(el("td",{},n));x.users.forEach(u=>tr.append(el("td",{class:"num"},f(u.summary[k]))));t.append(tr)});
    const tr=el("tr");tr.append(el("td",{},"Ort. tutarlılık"));x.users.forEach(u=>tr.append(el("td",{class:"num"},u.mean_consistency??"—")));t.append(tr);
    $("cmpTable").replaceChildren(t);
    svg.replaceChildren();const all=x.users.flatMap(u=>u.series);if(!all.length)return emptyChart(svg,"Bu egzersizde kayıt yok");
    const W=720,H=260,L=44,R=12,T=12,B=34,n=Math.max(...x.users.map(u=>u.series.length)),maxV=Math.max(...all.map(p=>p.actual))*1.1||1;
    const X=i=>L+(n<=1?(W-L-R)/2:(i-1)*(W-L-R)/(n-1)),Y=axes(svg,W,H,L,R,T,B,maxV,"Set sırası",unit.trim());
    x.users.forEach((u,k)=>{if(!u.series.length)return;svg.append(s_("path",{d:u.series.map((p,i)=>(i?"L":"M")+X(p.i).toFixed(1)+" "+Y(p.actual).toFixed(1)).join(" "),fill:"none",stroke:STCOL[k],"stroke-width":2}));
      svg.append(s_("text",{x:L+8+k*140,y:T+12,fill:STCOL[k],"font-size":12},"● "+u.user))});
  }catch(e){$("cmpTable").textContent=e.message}}
$("cSource").onchange=loadCmpUsers;$("cExercise").onchange=loadCompare;$("cA").onchange=loadCompare;$("cB").onchange=loadCompare;

// ---------------- Replay ----------------
const replay={fig:new Figure($("rFig"),{accent:"#3fd0a0"}),data:null,t:0,playing:false};
async function loadReplaySets(keep=false){try{const x=await api("/api/replay/sets?source="+$("rSource").value),prev=$("rSet").value;
  if(keep&&replay.playing)return;
  $("rSet").replaceChildren(...(x.sets.length?x.sets.map(s=>el("option",{value:s.id},fmtDate(s.recorded_at)+" · ist."+(s.station_id??"?")+" · "+s.user_id+" · "+(EXN[s.exercise]||s.exercise)+" set "+s.set_index+" · "+s.actual+"/"+s.target+(s.label?" · ["+s.label+"]":"")+" · "+s.n_samples+" örnek")):[el("option",{value:""},"Bu kaynakta örnekli set yok")]));
  if(keep&&prev&&x.sets.some(s=>String(s.id)===prev)){$("rSet").value=prev;return}
  await loadReplay()}catch(e){$("rInfo").textContent=e.message}}
async function loadReplay(){const id=$("rSet").value;replay.data=null;replay.playing=false;$("rPlay").textContent="▶ Oynat";
  if(!id){emptyChart($("rChart"),"Replay için önce ESP32 ile bir set kaydedin (bench veya sensor)",720,240);$("rInfo").textContent="";return}
  try{const x=await api("/api/replay?set_id="+id);replay.data=x;replay.t=0;$("rLabel").value=x.set.label||"";
    const m=x.metrics||{},ex=x.set.exercise;
    $("rInfo").textContent=x.set.user_id+" · "+(EXN[ex]||ex)+" · istasyon "+(x.set.station_id??"?")+" · "+x.set.actual+"/"+x.set.target+unitOf(ex)+
      (REP.has(ex)?" · yarım "+(m.half_reps??"—")+" · tekrar süresi "+fmt(m.rep_time_mean_s,2)+" sn · tempo "+fmt(m.tempo_rpm,0)+"/dk · tutarlılık "+fmt(m.consistency,0):" · toplam pozisyon "+fmt(m.hold_total_s)+" sn · kopma "+(m.hold_breaks??"—"))+
      " · geçersiz ölçüm %"+fmt((m.invalid_ratio||0)*100,0)+" · kalibrasyon "+(x.cal?x.cal.join("–")+" cm":"—");
    drawReplayChart()}catch(e){$("rInfo").textContent=e.message}}
function drawReplayChart(){const x=replay.data,svg=$("rChart");svg.replaceChildren();const S=x.samples,W=720,H=240,L=44,R=12,T=12,B=30;
  const vals=S.map(s=>s[1]).filter(v=>v!=null).concat(x.cal||[]),maxV=Math.max(...vals)*1.12||1,dur=S[S.length-1][0]||1;
  const Y=axes(svg,W,H,L,R,T,B,maxV,"Zaman (sn) · toplam "+fmt(dur)+" sn","cm"),X=t=>L+t/dur*(W-L-R);
  for(const c of x.cal||[])svg.append(s_("line",{x1:L,x2:W-R,y1:Y(c),y2:Y(c),stroke:"#3a4c58","stroke-dasharray":"5 4"}));
  let d="",pen=false;for(const[t,v]of S){if(v==null){pen=false;continue}d+=(pen?"L":"M")+X(t).toFixed(1)+" "+Y(v).toFixed(1);pen=true}
  svg.append(s_("path",{d,fill:"none",stroke:"#3fd0a0","stroke-width":1.8}));
  for(const[t,v]of S)if(v==null)svg.append(s_("line",{x1:X(t),x2:X(t),y1:H-B-4,y2:H-B,stroke:"#ff6b6b"}));
  replay.head=s_("line",{x1:L,x2:L,y1:T,y2:H-B,stroke:"#fff","stroke-width":1.2});svg.append(replay.head);replay.X=X;replay.dur=dur}
function replayFrame(dt){const x=replay.data;if(replay.playing){replay.t+=dt*Number($("rSpeed").value);if(replay.t>=replay.dur){replay.t=replay.dur;replay.playing=false;$("rPlay").textContent="▶ Tekrar oynat"}}
  const S=x.samples;let i=S.findIndex(s=>s[0]>=replay.t);if(i<0)i=S.length-1;
  let d=S[i][1];if(i>0&&S[i-1][1]!=null&&d!=null){const a=S[i-1],b=S[i];d=a[1]+(b[1]-a[1])*(replay.t-a[0])/((b[0]-a[0])||1)}
  replay.fig.setMeasurement(x.set.exercise,d,x.cal,d!=null);replay.fig.frame(dt);
  const p=replay.X(replay.t);replay.head.setAttribute("x1",p);replay.head.setAttribute("x2",p);
  if(replay.playing)$("rSeek").value=Math.round(replay.t/replay.dur*1000);
  $("rPhase").textContent=fmt(replay.t,1)+" sn · "+(d==null?"geçersiz ölçüm (model durur)":fmt(d)+" cm")}
$("rPlay").onclick=()=>{if(!replay.data)return;if(replay.t>=replay.dur)replay.t=0;replay.playing=!replay.playing;$("rPlay").textContent=replay.playing?"⏸ Duraklat":"▶ Oynat"};
$("rSeek").oninput=()=>{if(replay.data){replay.t=$("rSeek").value/1000*replay.dur}};
$("rSource").onchange=()=>loadReplaySets();$("rSet").onchange=loadReplay;
$("rSaveLabel").onclick=async()=>{if(!replay.data||!$("rLabel").value)return;try{await api("/api/label",{set_id:replay.data.set.id,label:$("rLabel").value});$("rLabelMsg").textContent="Kaydedildi";if(isCoach())loadMotion()}catch(e){$("rLabelMsg").textContent=e.message}};

// ---------------- AI Coach ----------------
let coachState=null;
async function loadCoachUsers(){
  if(isAthlete()){
    $("user").replaceChildren(el("option",{value:auth.user_id},auth.user_id+(auth.name?" · "+auth.name:"")));
    $("user").value=auth.user_id;
    await loadCoach();
    return;
  }
  const src=$("mode").value==="demo"?"synthetic":"real",prev=$("user").value;
  try{const x=await api("/api/history/users?source="+src);
    $("user").replaceChildren(...(x.users.length?x.users.map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:""))):[el("option",{value:""},"Kayıtlı sporcu yok")]));
    if(x.users.some(u=>u.user_id===prev))$("user").value=prev}catch(e){}
  await loadCoach()}
function setCoachEnabled(ok){for(const id of ["predict","recommend"])$(id).disabled=!ok}
async function loadCoach(){
  const mode=$("mode").value,user=$("user").value,ex=$("exercise").value,w=$("modeWarning");
  $("explain").replaceChildren(el("p",{class:"muted"},"Bir tahmin veya öneri yapınca, modelin kullandığı veriler ve ağırlıkları burada açıklanır."));
  $("recCard").textContent='Sınırları girip "Hedef öner"e basın.';$("recChart").replaceChildren();resetGauge();
  if(!user){coachState=null;w.className="banner bad";w.textContent=mode==="real"?"Gerçek veri yok: henüz doğrulanmış sensör veya manuel kayıt bulunmuyor. Gerçek veri modeli sonuç üretmez.":"Sentetik veri yüklenmemiş: sunucuyu python app.py --demo ile başlatın.";
    $("analysis").textContent="—";$("miniChart").replaceChildren();setCoachEnabled(false);return}
  try{const x=coachState=await api(`/api/coach?mode=${mode}&user=${encodeURIComponent(user)}&exercise=${ex}`);
    const R=x.readiness;
    if(mode==="demo"){w.className="banner";w.textContent="Sentetik demo modeli: sonuçlar yapay veriye dayanır, gerçek sporcu performansının kanıtı veya antrenman reçetesi değildir."}
    else if(x.data_note==="insufficient"){w.className="banner bad";w.textContent=`Gerçek veri yetersiz (${EXN[ex]}): ${R.usable_rows} kullanılabilir set / ${R.users} sporcu var; eğitim için en az 20 set, 4 sporcu ve hem başarılı hem başarısız setler gerekir. Model sonuç üretmez.`}
    else{w.className="banner ok";w.textContent="Gerçek veri modeli (keşifsel): küçük veri setinde skor kalibre edilmiş olasılık değildir."}
    if(!x.model.trained&&!(mode==="real"&&x.data_note==="insufficient")){w.className="banner bad";w.textContent+=" · Bu egzersiz için eğitilmiş model yok: Model Lab'da eğitin."}
    setCoachEnabled(x.model.trained&&!!x.analysis);
    const a=x.analysis,c=$("analysis");
    if(!a){c.textContent="Bu sporcunun bu egzersizde kaydı yok.";$("miniChart").replaceChildren();return}
    const unit=unitOf(ex);c.replaceChildren(el("strong",{},(x.name||x.user)+" · "+EXN[ex]));const dl=el("dl");
    [["Kayıtlı set",a.sets],["Son hedef / gerçekleşen",a.last_target+" / "+a.last_actual+unit],["Son "+a.recent_sets+" set başarı",pct(a.recent_success_rate)],
     ["Son setler ortalaması",a.recent_mean_actual+unit],["Eğilim (set başına)",a.trend_per_set==null?"—":(a.trend_per_set>0?"▲ +":"▼ ")+a.trend_per_set+unit],["Ortalama dinlenme",a.mean_rest_s+" sn"]]
      .forEach(([k,v])=>dl.append(el("dt",{},k),el("dd",{},v)));c.append(dl);
    $("target").value=a.last_target;$("rest").value=Math.round(a.mean_rest_s);
    // default limits around the athlete's last target (saved limits, if any, replace them)
    $("lMin").value=Math.max(1,Math.round(a.last_target*.6));$("lMax").value=Math.round(a.last_target*1.4)+1;
    try{const lim=(await api("/api/limits?user="+encodeURIComponent(user)+"&exercise="+ex)).limits;
      if(lim){$("lMin").value=lim.min_target;$("lMax").value=lim.max_target;$("lStep").value=lim.max_step_pct;$("lScore").value=lim.min_score}}catch(e){}
    miniChart(x.recent);
  }catch(e){w.className="banner bad";w.textContent=e.message;setCoachEnabled(false)}
}
function miniChart(rs){const svg=$("miniChart");svg.replaceChildren();if(!rs.length)return;
  const W=360,H=120,L=8,R=8,T=10,B=18,n=rs.length,maxV=Math.max(...rs.map(r=>Math.max(r.actual,r.target)))*1.15||1,bw=(W-L-R)/n;
  const Y=v=>T+(H-T-B)*(1-v/maxV);
  rs.forEach((r,i)=>{const ok=r.actual>=r.target,x=L+i*bw;
    svg.append(s_("rect",{x:x+3,y:Y(r.actual),width:bw-6,height:Y(0)-Y(r.actual),rx:3,fill:ok?"#3fd0a0":"#ff6b6b",opacity:.85}));
    svg.append(s_("line",{x1:x+1,x2:x+bw-1,y1:Y(r.target),y2:Y(r.target),stroke:"#e7eef3","stroke-width":1.5,"stroke-dasharray":"3 2"}))});
  svg.append(s_("text",{x:L,y:H-4,fill:"#7f919d","font-size":10},"Son "+n+" set · çubuk: gerçekleşen (yeşil = hedef tuttu) · kesikli: hedef"))}
function resetGauge(){$("garc").setAttribute("stroke-dasharray","0 100");$("garc").style.opacity=0;$("gval").textContent="—";$("result").textContent="Tahmin için butona basın"}
function explain(x,kind){
  const box=$("explain"),a=coachState?.analysis,inp=x.inputs||{},imp=x.feature_importances||{},unit=unitOf(x.exercise);box.replaceChildren();
  box.append(el("p",{},kind==="predict"?"Model bu set için aşağıdaki girdileri kullandı:":"Model her aday hedefi aşağıdaki girdilerle puanladı:"));
  const g=el("div",{class:"why"}),maxI=Math.max(...Object.values(imp),.01);
  const val=(k,v)=>k==="success_last3"?pct(v):k==="rest_before_s"?fmt(v,0)+" sn":k==="set_index"?fmt(v,0):fmt(v,1)+unit;
  for(const k of Object.keys(FEAT)){if(!(k in imp))continue;
    const v=k==="target"&&!(k in inp)?"aday":(k in inp?val(k,inp[k]):"—"),bar=el("div",{class:"ibar",title:"önem "+fmt(imp[k]*100,0)+"%"}),b=el("b");b.style.width=(imp[k]/maxI*100)+"%";bar.append(b);
    g.append(el("span",{},FEAT[k]),el("span",{},v),bar)}
  box.append(g,el("small",{},"Çubuk: Random Forest'ın bu girdiye verdiği genel önem (eğitimde öğrenildi)."));
  const top=Object.entries(imp).sort((p,q)=>q[1]-p[1])[0],ul=el("ul");
  const li=t=>ul.append(el("li",{},t));
  li(x.mode==="demo"?"Veri: sentetik demo verisi (gerçek sporcu değil).":"Veri: bu sporcunun doğrulanmış gerçek kayıtları (sensör + manuel).");
  if(a)li(`Geçmiş: ${a.sets} set; son set hedef ${a.last_target}, gerçekleşen ${a.last_actual}${unit}; son ${a.recent_sets} sette başarı ${pct(a.recent_success_rate)}.`);
  if(top)li(`En etkili girdi: ${FEAT[top[0]]} (önem %${fmt(top[1]*100,0)}).`);
  if(kind==="rec"){const L=x.limits,c=x.candidates;
    li(`Adaylar ${c[0]?.target}–${c[c.length-1]?.target}${unit}: sınırlarınız (${L.min_target}–${L.max_target}) ve son hedefe göre en fazla ±%${L.max_step_pct} değişim.`);
    li(x.meets_min_score?`Skoru en az ${L.min_score} olan en yüksek aday seçildi: ${x.suggested_target}${unit}.`:`Hiçbir aday ${L.min_score} skoruna ulaşmadı; izin verilen en düşük hedef gösterildi.`)}
  li("Skor kalibre edilmiş olasılık veya antrenman reçetesi değildir; son kararı antrenör verir.");
  box.append(ul);
}
$("predict").onclick=async()=>{try{const x=await api("/api/predict",{mode:$("mode").value,user:$("user").value,exercise:$("exercise").value,target:Number($("target").value),rest:Number($("rest").value),set_index:Number($("idx").value)});
  const v=x.model_score*100;$("garc").style.opacity=1;$("garc").setAttribute("stroke-dasharray",Math.max(.5,v).toFixed(1)+" 100");$("garc").style.stroke=v>=60?"#3fd0a0":v>=40?"#f3c46b":"#ff6b6b";
  $("gval").textContent="%"+v.toFixed(0);$("result").textContent="Model başarı skoru · hedef "+x.target+unitOf(x.exercise)+(x.mode==="demo"?" · SENTETİK DEMO":" · keşifsel");explain(x,"predict")}
  catch(e){resetGauge();$("result").textContent=e.message}};
$("mode").onchange=loadCoachUsers;$("user").onchange=loadCoach;
$("exercise").onchange=loadCoach;
$("recommend").onclick=async()=>{try{const x=await api("/api/recommend",{mode:$("mode").value,user:$("user").value,exercise:$("exercise").value,rest:Number($("rest").value),set_index:Number($("idx").value),
    min_target:Number($("lMin").value),max_target:Number($("lMax").value),max_step_pct:Number($("lStep").value),min_score:Number($("lScore").value),save:$("lSave").checked});
  const c=$("recCard");c.replaceChildren(el("strong",{},"Önerilen hedef: "+x.suggested_target+" "+x.unit),el("p",{class:"muted"},"Model skoru %"+(x.suggested_score*100).toFixed(0)+(x.meets_min_score?"":" · minimum skora ulaşılamadı")));
  explain(x,"rec");
  const svg=$("recChart");svg.replaceChildren();const W=720,H=220,L=44,R=12,T=12,B=30,n=x.candidates.length,bw=(W-L-R)/n;const Y=axes(svg,W,H,L,R,T,B,100,"Aday hedef ("+x.unit+")","skor %");
  svg.append(s_("line",{x1:L,x2:W-R,y1:Y(x.limits.min_score*100),y2:Y(x.limits.min_score*100),stroke:"#f3c46b","stroke-dasharray":"5 4"}));
  x.candidates.forEach((cd,i)=>{const h=cd.score*100;svg.append(s_("rect",{x:L+i*bw+2,y:Y(h),width:Math.max(2,bw-4),height:Y(0)-Y(h),rx:2,fill:cd.target===x.suggested_target?"#3fd0a0":"#2f5f86"}));
    if(n<=20||i%Math.ceil(n/20)===0)svg.append(s_("text",{x:L+i*bw+bw/2,y:H-B+14,"text-anchor":"middle",fill:"#7f919d","font-size":10},cd.target))})}catch(e){$("recCard").textContent=e.message}};

// ---------------- Model Lab ----------------
function cmTable(cm,title,labels=["başarısız","başarılı"]){const t=el("table",{class:"cm"}),tot=cm.flat().reduce((a,b)=>a+b,0)||1;
  t.append(el("caption",{},title));
  const h=el("tr");h.append(el("th"),...labels.map(l=>el("th",{},"Tahmin: "+l)));t.append(h);
  cm.forEach((row,i)=>{const tr=el("tr");tr.append(el("th",{style:"text-align:right"},"Gerçek: "+labels[i]));
    row.forEach((v,j)=>{const td=el("td",{class:"v",title:v+" set"},String(v));td.style.background=(i===j?"rgba(63,208,160,":"rgba(255,107,107,")+(0.12+0.7*v/tot).toFixed(2)+")";tr.append(td)});t.append(tr)});return t}
async function loadDataset(){try{const x=await api("/api/dataset"),S=x.sources;
  const card=(src,title,tag,note)=>{const d=el("div",{class:"src"}),s=S[src]||{sets:0,users:0,per_exercise:{}};
    d.append(el("span",{class:"tag "+tag},title),el("b",{},s.sets),el("small",{},s.users+" sporcu · "+EXERCISES.map(e=>EXN[e]+" "+(s.per_exercise[e]||0)).join(" · ")),el("small",{},note));return d};
  $("sources").replaceChildren(card("synthetic","SENTETİK","sim","Yalnızca demo modelleri (D: başarı skoru, P: kapasite)"),card("sensor","GERÇEK SENSÖR","real","Gerçek model"),card("manual","GERÇEK MANUEL","real","Gerçek model"),card("bench","MASAÜSTÜ TEST","","AI modeline girmez (replay, 2. model)"));
  const r=el("div",{class:"ready"});
  for(const e of EXERCISES){const R=x.real_readiness[e],ok=R.ready;
    r.append(el("span",{class:"chip "+(ok?"ok":"bad")},ok?"Yeterli":"Yetersiz"),el("span",{},EXN[e]),el("span",{class:"muted"},`${R.usable_rows}/${x.rules.min_rows} set · ${R.users}/${x.rules.min_users} sporcu · ${R.classes===2?"iki sonuç var":"iki sonuç yok"}`))}
  const allBad=EXERCISES.every(e=>!x.real_readiness[e].ready);
  $("readiness").replaceChildren(r,el("p",{class:allBad?"banner bad":"muted",style:"margin-top:12px"},allBad?`Gerçek veri yetersiz (${x.real_sets} gerçek set). Gerçek veri modeli eğitilemez ve sonuç üretmez; değerlendirme için sentetik demo modeli kullanılır.`:"Kullanılabilir set = sporcunun ilk seti hariç (ilk sette geçmiş yoktur)."));
}catch(e){$("sources").textContent=e.message}}
async function metrics(){const mode=$("labMode").value;
  try{const x=await api("/api/metrics?mode="+mode),g=$("metricGrid");g.replaceChildren();
  const ban=$("metrics");ban.className="banner"+(Object.keys(x.models||{}).length?"":" bad");
  ban.textContent=!Object.keys(x.models||{}).length?(mode==="real"?"Gerçek veri modeli eğitilmedi. Yeterli gerçek veri olmadan sonuç üretilmez.":"Demo modeli eğitilmedi: Modeli eğit'e basın veya python app.py --demo ile başlatın."):
    mode==="demo"?"Sentetik demo: gerçek sporcu doğruluğunun kanıtı değildir.":"Keşifsel gerçek veri modeli: küçük veri setinde genelleme kanıtlanmaz.";
  const P=x.params;
  $("params").replaceChildren(...(P?[(()=>{const dl=el("dl");[["Algoritma","RandomForestClassifier (scikit-learn)"],["Ağaç sayısı (n_estimators)",P.n_estimators],["En fazla derinlik (max_depth)",P.max_depth],
      ["Yaprakta en az örnek",P.min_samples_leaf],["random_state",P.random_state],["Eğitim/test ayrımı","Sporcuya göre (GroupShuffleSplit) · test %"+Math.round(.3*100)],["Baseline","DummyClassifier (prior)"],["Karar eşiği",P.threshold],
      ["Eğitim verisi",x.dataset?x.dataset.sets+" set · "+x.dataset.users+" sporcu · "+x.dataset.sources.map(s=>SRCN[s]||s).join(", "):"—"]].forEach(([k,v])=>dl.append(el("dt",{},k),el("dd",{},v)));return dl})(),
      el("p",{class:"muted"},"Girdiler: "+P.features.map(f=>FEAT[f]||f).join(", ")+". Mevcut setin sonucu girdi değildir.")]:[el("p",{class:"muted"},"Model raporu yok veya eski sürüm: modeli yeniden eğitin.")]));
  for(const[k,v]of Object.entries(x.models||{})){const box=el("div",{class:"card"});box.append(el("h3",{},EXN[k]||k));
    if(!v.random_forest){box.append(el("p",{class:"muted"},"Eğitilmedi: yetersiz veri"+(v.usable_rows!=null?` (${v.usable_rows} kullanılabilir set, ${v.users} sporcu)`:"")+". Sonuç üretilmez."));g.append(box);continue}
    box.append(el("p",{class:"muted"},"Eğitim: "+v.train_rows+" set / "+v.train_users+" sporcu · Test: "+v.test_rows+" set / "+v.test_users+" sporcu"+(v.test_success_rate!=null?" · testte başarı oranı "+pct(v.test_success_rate):"")));
    const t=el("table"),hr=el("tr");["Metrik","Random Forest","Baseline","Fark"].forEach(c=>hr.append(el("th",{},c)));t.append(hr);
    [["Accuracy","accuracy",1],["Balanced accuracy","balanced_accuracy",1],["F1-score","f1",1],["Brier (düşük iyi)","brier",0]].forEach(([n,key,isPct])=>{const tr=el("tr");tr.append(el("td",{},n));
      const a=v.random_forest[key],b=v.baseline[key];for(const m of[a,b])tr.append(el("td",{class:"num"},m==null?"—":isPct?(m*100).toFixed(1)+"%":m.toFixed(3)));
      const d=a!=null&&b!=null?a-b:null,better=d==null?null:isPct?d>0:d<0;tr.append(el("td",{class:"num delta "+(better==null?"":better?"up":"down")},d==null?"—":(d>0?"+":"")+(isPct?(d*100).toFixed(1)+" puan":d.toFixed(3))));t.append(tr)});box.append(t);
    const two=el("div",{style:"display:flex;flex-wrap:wrap;gap:16px"});
    if(v.random_forest.confusion_matrix)two.append(cmTable(v.random_forest.confusion_matrix,"Confusion matrix · Random Forest"));
    if(v.baseline.confusion_matrix)two.append(cmTable(v.baseline.confusion_matrix,"Confusion matrix · Baseline"));box.append(two);
    if(v.feature_importances){const w=el("div",{class:"explain"}),gg=el("div",{class:"why"}),mx=Math.max(...Object.values(v.feature_importances));
      for(const[f,i]of Object.entries(v.feature_importances).sort((p,q)=>q[1]-p[1])){const bar=el("div",{class:"ibar"}),b=el("b");b.style.width=(i/mx*100)+"%";bar.append(b);gg.append(el("span",{},FEAT[f]||f),el("span",{},fmt(i*100,0)+"%"),bar)}
      w.append(el("small",{},"Girdi önemleri"),gg);box.append(w)}
    g.append(box)}
  }catch(e){$("metrics").textContent=e.message}}
async function loadLab(){await Promise.all([loadDataset(),metrics(),loadCapacity(),loadMotion()])}
$("labMode").onchange=metrics;
$("train").onclick=async()=>{const b=$("train");b.disabled=true;$("metrics").className="banner";$("metrics").textContent="Eğitiliyor...";try{await api("/api/train",{mode:$("labMode").value});await loadLab();loadCoach()}catch(e){$("metrics").className="banner bad";$("metrics").textContent=e.message}finally{b.disabled=false}};
async function loadMotion(){try{const x=await api("/api/motion/metrics?source="+$("mSource").value),c=$("mCard");c.replaceChildren();
  c.append(el("p",{},"Etiketli set: "+(Object.entries(x.labelled_now||{}).map(([k,v])=>k+" "+v).join(", ")||"yok")+" · durum: "+(x.status==="trained"?"eğitildi":x.status==="not trained"?"eğitilmedi":x.status||"—")));
  if(x.random_forest){c.append(el("p",{},"Ayrım: "+x.split+" · eğitim "+x.train_rows+" / test "+x.test_rows+" set · RF dengeli doğruluk %"+(x.random_forest.balanced_accuracy*100).toFixed(0)+" · baseline %"+(x.baseline.balanced_accuracy*100).toFixed(0)+" · F1 (makro) "+x.random_forest.f1_macro));
    c.append(cmTable(x.random_forest.confusion_matrix,"Confusion matrix · Random Forest",x.labels));if(x.note)c.append(el("p",{class:"muted"},x.note))}}catch(e){$("mCard").textContent=e.message}}
$("mSource").onchange=loadMotion;$("mTrain").onclick=async()=>{try{await api("/api/motion/train",{source:$("mSource").value})}catch(e){$("mCard").textContent=e.message}loadMotion()};

// ---------------- start & auth ----------------
function stopTimers(){timers.forEach(clearInterval);timers=[];}
function enterApp(me){
  auth=me;
  $("loginScreen").hidden=true;
  document.querySelector(".app").hidden=false;
  document.body.classList.toggle("role-coach",isCoach());
  document.body.classList.toggle("role-athlete",isAthlete());
  $("authUser").textContent=(me.name||me.user_id)+" · "+(isCoach()?"Antrenör":"Sporcu");
  const athNav=document.querySelector('nav a[data-page="athletes"] span');
  if(athNav)athNav.textContent=isAthlete()?"Profilim":"Athletes";
  const planNav=document.querySelector('nav a[data-page="plans"] span');
  if(planNav)planNav.textContent=isAthlete()?"Programım":"Training Plans";
  resetPlans();
  if(isAthlete()&&demo.on)setDemo(false);
  stations.forEach(s=>{s.node.hidden=false;const l=document.querySelector(`.link[data-st="${s.i}"]`);if(l)l.hidden=false;});
  $("vsBanner").hidden=true;$("athLiveNote").hidden=true;
  route();
  const qs=new URLSearchParams(location.search);   // ?demo=1 (&a=squat&b=hang): start the demo directly (presentations)
  if(isCoach()&&qs.get("demo")==="1"){if(EXERCISES.includes(qs.get("a")))$("demoExA").value=qs.get("a");if(EXERCISES.includes(qs.get("b")))$("demoExB").value=qs.get("b");setDemo(true);
    const warp=Math.min(60,Number(qs.get("warp"))||0);for(let t=0;t<warp;t+=1/60)demo.ath.forEach(x=>x.step(1/60))}   // warp: test aid (skip ahead N s)
  stopTimers();
  pollLive();refresh();
  timers.push(setInterval(pollLive,250),setInterval(refresh,3000),setInterval(()=>{if(document.visibilityState==="visible"&&page==="athletes")loadReplaySets(true)},15000),setInterval(()=>{if(document.visibilityState==="visible"&&page==="plans")pollPlans()},3000));
  loadHistUsers();loadReplaySets();loadCoachUsers();
  if(isCoach()){loadUsers();loadCmpUsers();}
}
$("loginForm").onsubmit=async ev=>{
  ev.preventDefault();
  $("loginErr").hidden=true;$("loginBtn").disabled=true;
  try{
    const x=await api("/api/login",{user_id:$("loginUser").value.trim(),password:$("loginPass").value});
    $("loginPass").value="";
    enterApp({authenticated:true,user_id:x.user_id,role:x.role,name:x.name,local:auth.local});
  }catch(e){
    $("loginErr").textContent=e.message;$("loginErr").hidden=false;
  }finally{$("loginBtn").disabled=false;}
};
$("logoutBtn").onclick=async()=>{
  try{await api("/api/logout",{});}catch(e){}
  stopTimers();
  resetPlans();
  if(demo.on)setDemo(false);
  auth={authenticated:false,user_id:null,role:null,name:null,local:auth.local};
  document.body.classList.remove("role-coach","role-athlete");
  document.querySelector(".app").hidden=true;
  $("loginScreen").hidden=false;
  $("loginUser").focus();
};
(async()=>{
  try{
    const me=await api("/api/me");
    auth=me;
    if(me.authenticated) enterApp(me);
    else{ $("loginScreen").hidden=false; document.querySelector(".app").hidden=true; }
  }catch(e){ $("loginScreen").hidden=false; document.querySelector(".app").hidden=true; }
  requestAnimationFrame(frame);
})();
