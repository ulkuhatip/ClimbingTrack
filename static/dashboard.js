// ClimbTrack coach dashboard (two stations). Plain ES module, no framework. All values come from the local API.
import {Figure} from "./figure.js";
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard",pullup:"Barfiks (eski kayıt)"};
const REP=new Set(["pushup","squat","pullup"]);
const unitOf=ex=>REP.has(ex)?" tekrar":" sn";
const STCOL=["#5fb4ff","#f2a65a"];
async function api(path,body){const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});const x=await r.json();if(!r.ok)throw Error(x.error||"İstek başarısız");return x}
function el(tag,attrs={},text){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const NS="http://www.w3.org/2000/svg";function s_(tag,a={},text){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const fmt=(v,d=1)=>v==null||Number.isNaN(Number(v))?"—":Number(v).toFixed(d);
const fmtDate=s=>s?new Date(s).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"}):"—";
for(const id of ["cExercise","hExercise","exercise"])for(const k of ["pushup","squat","plank","hang"])$(id).append(el("option",{value:k},EXN[k]+(REP.has(k)?" (tekrar)":" (sn)")));
setInterval(()=>{$("clock").textContent=new Date().toLocaleTimeString("tr-TR")},1000);

// ---------------- Live stations ----------------
const DELAY=450;             // ms: play samples slightly behind real time so motion is smooth (data arrives 5x/s)
const stations=[1,2].map(i=>{
  const node=$("stationTpl").content.firstElementChild.cloneNode(true);node.classList.add("st"+i);$("stations").append(node);
  const q=c=>node.querySelector("."+c);q("sname").textContent="İstasyon "+i;
  return {i,node,q,fig:new Figure(q("fig"),{accent:STCOL[i-1]}),buf:[],offset:null,boot:null,live:{},lastD:null};
});
let lastSampleId=0;
function stationText(s){
  const L=s.live,q=s.q,ex=L.exercise||"pushup",run=L.state==="RUN";
  q("user").textContent=L.user_id?(L.user_name||L.name||L.user_id)+" · "+L.user_id+(L.rfid_uid?" · kart "+L.rfid_uid:""):"Kart bekleniyor";
  q("ex").textContent=EXN[ex]||ex;q("src").textContent=L.source?(L.source==="bench"?"MASAÜSTÜ TEST":"GERÇEK SENSÖR")+" · "+(L.channel||"").toUpperCase():"";
  const conn=q("conn");
  if(!L.connected){conn.textContent="Bağlantı yok";conn.className="conn badge bad"}
  else if(!L.sensor_ok){conn.textContent="Sensör yanıtı yok";conn.className="conn badge bad"}
  else{conn.textContent="Bağlı · "+fmt(L.age_s,1)+" sn önce";conn.className="conn badge ok"}
  q("dist").textContent=L.connected&&L.sensor_ok&&L.distance!=null?fmt(L.distance)+" cm":"—";
  if(REP.has(ex)){q("countLbl").textContent="Tekrar (tam · yarım)";q("count").textContent=run?L.reps+" · "+L.half_reps:"—"}
  else{q("countLbl").textContent="Pozisyonda (şu an · en uzun)";q("count").textContent=run?fmt(L.hang||0)+" · "+fmt(L.hold_longest||0)+" sn":"—"}
  q("target").textContent=L.target!=null?fmt(L.target,0)+unitOf(ex):"—";
  const prog=run&&L.target?(REP.has(ex)?L.reps:(L.hold_longest||0))/L.target:0;q("bar").firstChild.style.width=Math.min(100,prog*100)+"%";
  const st=q("state");st.textContent=run?(L.armed?"SET SÜRÜYOR":"BAŞLANGIÇ POZ."):L.state==="REST"?"DİNLENME":L.user_id?"HAZIR":"BOŞ";st.style.color=run?"var(--accent)":"";
  q("elapsed").textContent=run&&L.elapsed!=null?fmt(L.elapsed)+" sn":"—";
  q("rest").textContent=L.state==="REST"&&L.rest!=null?Math.floor(L.rest)+" / "+fmt(L.rest_plan,0)+" sn":"— / "+fmt(L.rest_plan,0)+" sn";
  const ov=q("overlay");
  if(!L.connected){ov.textContent=L.updated_at?"BAĞLANTI YOK · model durduruldu":"İstasyondan veri gelmedi";ov.classList.add("on")}
  else if(!L.sensor_ok){ov.textContent="SENSÖR YANITI YOK · model durduruldu";ov.classList.add("on")}
  else ov.classList.remove("on");
}
async function pollLive(){
  try{
    const x=await api("/api/live?after="+lastSampleId);const now=performance.now();
    for(const L of x.stations){const s=stations[L.station_id-1];s.live=L;stationText(s)}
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
  }catch(e){for(const s of stations){s.live.connected=false;stationText(s)}}
}
function valueAt(buf,t){   // linear interpolation between valid neighbours; null inside an invalid gap
  if(!buf.length)return null;let i=buf.findIndex(b=>b.t>=t);
  if(i===-1)return buf[buf.length-1].d;if(i===0)return buf[0].d;
  const a=buf[i-1],b=buf[i];if(a.d==null||b.d==null)return(t-a.t<b.t-t?a.d:b.d);
  return a.d+(b.d-a.d)*(t-a.t)/(b.t-a.t||1);
}
function drawSpark(s){
  const c=s.q("spark"),w=c.clientWidth,h=c.clientHeight;if(c.width!==w*2){c.width=w*2;c.height=h*2}
  const g=c.getContext("2d");g.setTransform(2,0,0,2,0,0);g.clearRect(0,0,w,h);
  const L=s.live,cal=[L.cal_a,L.cal_b].filter(v=>v!=null),tEnd=s.offset==null?0:performance.now()-s.offset-DELAY,t0=tEnd-20000;
  const pts=s.buf.filter(b=>b.t>=t0);const vals=pts.map(p=>p.d).filter(v=>v!=null).concat(cal);
  if(!vals.length){g.fillStyle="#6c7b7e";g.font="12px system-ui";g.fillText("Ölçüm yok",10,h/2);return}
  const lo=Math.max(0,Math.min(...vals)-5),hi=Math.max(...vals)+5,X=t=>(t-t0)/20000*w,Y=v=>h-4-(v-lo)/(hi-lo||1)*(h-8);
  g.setLineDash([4,4]);g.strokeStyle="#7b8f92";g.lineWidth=1;for(const v of cal){g.beginPath();g.moveTo(0,Y(v));g.lineTo(w,Y(v));g.stroke();g.fillStyle="#8a9ea1";g.font="10px system-ui";g.fillText(fmt(v,0),w-22,Y(v)-2)}
  g.setLineDash([]);g.strokeStyle=STCOL[s.i-1];g.lineWidth=1.6;g.beginPath();let pen=false;
  for(const p of pts){if(p.d==null){pen=false;continue}const x=X(p.t),y=Y(p.d);pen?g.lineTo(x,y):g.moveTo(x,y);pen=true}g.stroke();
}
function phaseText(s,d){
  const L=s.live,ex=L.exercise;if(d==null||L.cal_a==null)return "";
  if(REP.has(ex)){const p=(d-L.cal_a)/(L.cal_b-L.cal_a);return "hareket oranı p = "+fmt(Math.max(0,Math.min(1,p)),2)+" (0 = başlangıç, 1 = tam)"}
  return (d>=L.cal_a&&d<=L.cal_b?"POZİSYONDA":"pozisyon dışı")+" · bant "+fmt(L.cal_a,0)+"–"+fmt(L.cal_b,0)+" cm";
}
let lastFrame=performance.now();
function frame(now){
  const dt=Math.min(.1,(now-lastFrame)/1000);lastFrame=now;
  for(const s of stations){
    const L=s.live,ok=L.connected&&L.sensor_ok;
    const d=ok&&s.offset!=null?valueAt(s.buf,now-s.offset-DELAY):null;
    s.fig.setMeasurement(L.exercise||"pushup",d,[L.cal_a,L.cal_b],ok&&d!=null);
    s.fig.frame(dt);s.q("phase").textContent=ok?phaseText(s,d):"";drawSpark(s);
  }
  if(replay.data)replayFrame(dt);
  requestAnimationFrame(frame);
}
window.addEventListener("resize",()=>{for(const s of stations)s.fig.resize();replay.fig.resize()});

// ---------------- Records / status ----------------
async function refresh(){
  try{const x=await api("/api/status?source="+$("source").value);document.body.classList.toggle("remote",!x.local);$("viewMode").textContent=x.local?"yerel (tam yetki)":"uzaktan izleme (salt okunur)";
    $("counts").textContent="Masaüstü: "+(x.counts.bench||0)+" | Gerçek: "+((x.counts.sensor||0)+(x.counts.manual||0))+" | Sentetik: "+(x.counts.synthetic||0)+" set";
    const f=$("stFilter").value,rows=x.rows.filter(r=>!f||String(r.station_id)===f);
    $("records").replaceChildren(...rows.map(r=>{const m=r.metrics?JSON.parse(r.metrics):{},tr=el("tr");const rep=REP.has(r.exercise);
      for(const v of [fmtDate(r.recorded_at),r.station_id??"—",r.user_id,r.session_id,r.set_index,EXN[r.exercise]||r.exercise,r.target,r.actual,rep?m.half_reps??"—":"—",
        rep&&m.rep_time_mean_s?fmt(m.rep_time_mean_s,2)+" sn":"—",rep&&m.tempo_rpm?fmt(m.tempo_rpm,0)+"/dk":"—",rep&&m.rom_mean_cm?fmt(m.rom_mean_cm)+" cm":(m.hold_breaks!=null&&!rep?m.hold_breaks+" kopma":"—"),
        m.consistency!=null?fmt(m.consistency,0):"—",fmt(r.rest_before_s,0)+(r.rest_measured===0?"*":""),r.source])tr.append(el("td",{},v));return tr}));
    for(const s of stations){const last=x.rows.find(r=>r.station_id===s.i);
      s.q("lastSet").textContent=last?"Son set: "+last.user_id+" · "+(EXN[last.exercise]||last.exercise)+" · "+last.actual+"/"+last.target+unitOf(last.exercise)+" · "+fmtDate(last.recorded_at):""}
    const l=x.live||{};$("lastCard").textContent="Son okunan kart (İst.1): "+(l.rfid_uid?l.rfid_uid+(l.user_id?" → "+l.user_id:""):"—");
  }catch(e){$("counts").textContent=e.message}}
async function loadUsers(){try{const x=await api("/api/users");$("users").replaceChildren(...x.users.map(u=>{const tr=el("tr");for(const v of [u.user_id,u.name||"—",u.rfid_uid||"—",u.sets])tr.append(el("td",{},v));return tr}))}catch(e){$("cardMsg").textContent=e.message}}
$("saveCard").onclick=async()=>{try{const x=await api("/api/users",{rfid_uid:$("cardUid").value,user_id:$("cardUser").value,name:$("cardName").value});$("cardMsg").textContent="Kaydedildi: "+x.user.rfid_uid+" → "+x.user.user_id+". Kartı tekrar okutun.";$("cardUid").value="";loadUsers()}catch(e){$("cardMsg").textContent=e.message}};
$("source").onchange=refresh;$("stFilter").onchange=refresh;

// ---------------- Charts ----------------
function axes(svg,W,H,L,R,T,B,maxV,xLabel,yLabel){
  const ph=H-T-B,step=maxV>200?50:maxV>80?20:maxV>40?10:maxV>15?5:maxV>6?2:1,Y=v=>T+ph-v/maxV*ph;
  for(let v=0;v<=maxV;v+=step)svg.append(s_("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#26363a"}),s_("text",{x:L-8,y:Y(v)+4,"text-anchor":"end",fill:"#acbab7","font-size":11},v));
  svg.append(s_("text",{x:L,y:H-6,fill:"#acbab7","font-size":11},xLabel),s_("text",{x:W-R,y:H-6,"text-anchor":"end",fill:"#acbab7","font-size":11},yLabel));return Y;
}
function emptyChart(svg,msg,W=720,H=260){svg.replaceChildren(s_("text",{x:W/2,y:H/2,"text-anchor":"middle",fill:"#acbab7","font-size":14},msg))}
async function loadHistUsers(){const src=$("hSource").value,prev=$("hUser").value;$("histBadge").textContent={synthetic:"SENTETİK",real:"GERÇEK",bench:"MASAÜSTÜ TEST"}[src];
  try{const x=await api("/api/history/users?source="+src);$("hUser").replaceChildren(...x.users.map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:"")+" ("+u.sets+" set)")));
  if(x.users.some(u=>u.user_id===prev))$("hUser").value=prev;await loadHistory()}catch(e){$("userCard").textContent=e.message}}
async function loadHistory(){const u=$("hUser").value,svg=$("chart");
  if(!u){$("userCard").textContent="Bu kaynakta kullanıcı kaydı yok.";emptyChart(svg,"Bu veri kaynağında kayıt yok");return}
  try{const x=await api("/api/history?source="+$("hSource").value+"&exercise="+$("hExercise").value+"&user="+encodeURIComponent(u));
    if($("hSource").value==="synthetic"&&$("mode").value==="demo")$("user").value=u;
    const c=$("userCard");c.replaceChildren(el("strong",{},"Kullanıcı "+x.user+(x.name?" · "+x.name:"")));const dl=el("dl"),unit=unitOf(x.exercise),S=x.summary,se=S[x.exercise];
    [["Toplam set",S.all.sets],["Seans",S.all.sessions??0],...["pushup","squat","plank","hang"].map(e=>[EXN[e]+" seti",S[e].sets]),
     [EXN[x.exercise]+" başarı oranı",se.sets?(se.success_rate*100).toFixed(0)+"%":"—"],[EXN[x.exercise]+" ortalama",se.sets?se.mean_actual+unit:"—"],[EXN[x.exercise]+" en iyi",se.sets?se.best_actual+unit:"—"],
     ["İlk kayıt",fmtDate(x.first_recorded)],["Son kayıt",fmtDate(x.last_recorded)]].forEach(([k,v])=>dl.append(el("dt",{},k),el("dd",{},v)));c.append(dl);drawChart(x.sets,unit)}catch(e){$("userCard").textContent=e.message}}
function drawChart(sets,unit){const svg=$("chart");svg.replaceChildren();if(!sets.length)return emptyChart(svg,"Bu egzersiz için kayıt yok");
  const W=720,H=260,L=44,R=12,T=12,B=34,pw=W-L-R,ph=H-T-B,n=sets.length,maxV=Math.max(...sets.map(r=>Math.max(r.actual,r.target)))*1.1||1;
  const X=i=>L+(n===1?pw/2:i*pw/(n-1)),Y=axes(svg,W,H,L,R,T,B,maxV,"Set sırası (eski → yeni)",unit.trim());
  sets.forEach((r,i)=>{if(i&&r.session_id!==sets[i-1].session_id){const xx=(X(i)+X(i-1))/2;svg.append(s_("line",{x1:xx,x2:xx,y1:T,y2:T+ph,stroke:"#334448","stroke-dasharray":"2 4"}))}});
  const path=k=>sets.map((r,i)=>(i?"L":"M")+X(i).toFixed(1)+" "+Y(r[k]).toFixed(1)).join(" ");
  svg.append(s_("path",{d:path("target"),fill:"none",stroke:"#8a9ea1","stroke-width":2,"stroke-dasharray":"6 4"}),s_("path",{d:path("actual"),fill:"none",stroke:"#338ced","stroke-width":2}));
  const tip=$("tip"),box=svg.parentNode;
  sets.forEach((r,i)=>{const ok=r.actual>=r.target;svg.append(s_("circle",{cx:X(i),cy:Y(r.actual),r:4.5,fill:ok?"#338ced":"#111b1e",stroke:ok?"#111b1e":"#338ced","stroke-width":2}));
    const hit=s_("rect",{x:X(i)-Math.max(pw/n/2,6),y:T,width:Math.max(pw/n,12),height:ph,fill:"transparent"});
    hit.addEventListener("mousemove",ev=>{tip.style.display="block";tip.textContent=r.session_id+" · set "+r.set_index+(r.station_id?" · ist."+r.station_id:"")+" — hedef "+r.target+unit+", gerçekleşen "+r.actual+unit+(ok?" ✓":" ✗")+", dinlenme "+r.rest_before_s+" sn";
      const b=box.getBoundingClientRect();let lx=ev.clientX-b.left+12;if(lx+tip.offsetWidth>b.width)lx=ev.clientX-b.left-tip.offsetWidth-12;tip.style.left=lx+"px";tip.style.top=(ev.clientY-b.top+12)+"px"});
    hit.addEventListener("mouseleave",()=>tip.style.display="none");svg.append(hit)})}
$("hSource").onchange=loadHistUsers;$("hUser").onchange=loadHistory;$("hExercise").onchange=loadHistory;

// ---------------- Comparison ----------------
async function loadCmpUsers(){const src=$("cSource").value;$("cmpBadge").textContent={synthetic:"SENTETİK",real:"GERÇEK",bench:"MASAÜSTÜ TEST"}[src];
  try{const x=await api("/api/history/users?source="+src),opts=()=>x.users.map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:"")));
    const a=$("cA").value,b=$("cB").value;$("cA").replaceChildren(...opts());$("cB").replaceChildren(...opts());
    if(x.users.some(u=>u.user_id===a))$("cA").value=a;if(x.users.length>1)$("cB").value=x.users.some(u=>u.user_id===b)&&b!==$("cA").value?b:x.users[1].user_id;await loadCompare()}catch(e){$("cmpTable").textContent=e.message}}
async function loadCompare(){const users=[...new Set([$("cA").value,$("cB").value].filter(Boolean))],svg=$("cmpChart");
  if(!users.length){$("cmpTable").textContent="Bu kaynakta kullanıcı yok.";return emptyChart(svg,"Kayıt yok")}
  try{const x=await api("/api/compare?source="+$("cSource").value+"&exercise="+$("cExercise").value+"&users="+users.join(","));const unit=unitOf(x.exercise);
    const t=el("table"),hr=el("tr");["",...x.users.map(u=>u.user+(u.name?" · "+u.name:""))].forEach(c=>hr.append(el("th",{},c)));t.append(hr);
    [["Set","sets",v=>v],["Seans","sessions",v=>v??"—"],["Başarı oranı","success_rate",v=>v==null?"—":(v*100).toFixed(0)+"%"],["Ortalama","mean_actual",v=>v==null?"—":v+unit],["En iyi","best_actual",v=>v==null?"—":v+unit]]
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
const replay={fig:new Figure($("rFig"),{accent:"#b4d99b"}),data:null,t:0,playing:false};
async function loadReplaySets(keep=false){try{const x=await api("/api/replay/sets?source="+$("rSource").value),prev=$("rSet").value;
  if(keep&&(replay.playing||(prev&&!x.sets.some(s=>String(s.id)===prev)&&false)))return;
  $("rSet").replaceChildren(...(x.sets.length?x.sets.map(s=>el("option",{value:s.id},fmtDate(s.recorded_at)+" · ist."+(s.station_id??"?")+" · "+s.user_id+" · "+(EXN[s.exercise]||s.exercise)+" set "+s.set_index+" · "+s.actual+"/"+s.target+(s.label?" · ["+s.label+"]":"")+" · "+s.n_samples+" örnek")):[el("option",{value:""},"Bu kaynakta örnekli set yok")]));
  if(keep&&prev&&x.sets.some(s=>String(s.id)===prev)){$("rSet").value=prev;return}
  await loadReplay()}catch(e){$("rInfo").textContent=e.message}}
async function loadReplay(){const id=$("rSet").value;replay.data=null;replay.playing=false;$("rPlay").textContent="▶ Oynat";
  if(!id){emptyChart($("rChart"),"Replay için önce bench/sensor kaynağından bir set kaydedin",720,240);return}
  try{const x=await api("/api/replay?set_id="+id);replay.data=x;replay.t=0;$("rLabel").value=x.set.label||"";
    const m=x.metrics||{},ex=x.set.exercise;
    $("rInfo").textContent=x.set.user_id+" · "+(EXN[ex]||ex)+" · istasyon "+(x.set.station_id??"?")+" · "+x.set.actual+"/"+x.set.target+unitOf(ex)+
      (REP.has(ex)?" · yarım "+(m.half_reps??"—")+" · tekrar süresi "+fmt(m.rep_time_mean_s,2)+" sn · tempo "+fmt(m.tempo_rpm,0)+"/dk · tutarlılık "+fmt(m.consistency,0):" · toplam pozisyon "+fmt(m.hold_total_s)+" sn · kopma "+(m.hold_breaks??"—"))+
      " · geçersiz ölçüm %"+fmt((m.invalid_ratio||0)*100,0)+" · kalibrasyon "+(x.cal?x.cal.join("–")+" cm":"—");
    drawReplayChart()}catch(e){$("rInfo").textContent=e.message}}
function drawReplayChart(){const x=replay.data,svg=$("rChart");svg.replaceChildren();const S=x.samples,W=720,H=240,L=44,R=12,T=12,B=30;
  const vals=S.map(s=>s[1]).filter(v=>v!=null).concat(x.cal||[]),maxV=Math.max(...vals)*1.12||1,dur=S[S.length-1][0]||1;
  const Y=axes(svg,W,H,L,R,T,B,maxV,"Zaman (sn) · toplam "+fmt(dur)+" sn","cm"),X=t=>L+t/dur*(W-L-R);
  for(const c of x.cal||[])svg.append(s_("line",{x1:L,x2:W-R,y1:Y(c),y2:Y(c),stroke:"#7b8f92","stroke-dasharray":"5 4"}));
  let d="",pen=false;for(const[t,v]of S){if(v==null){pen=false;continue}d+=(pen?"L":"M")+X(t).toFixed(1)+" "+Y(v).toFixed(1);pen=true}
  svg.append(s_("path",{d,fill:"none",stroke:"#b4d99b","stroke-width":1.8}));
  for(const[t,v]of S)if(v==null)svg.append(s_("line",{x1:X(t),x2:X(t),y1:H-B-4,y2:H-B,stroke:"#ef6b6b"}));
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
$("rSaveLabel").onclick=async()=>{if(!replay.data||!$("rLabel").value)return;try{await api("/api/label",{set_id:replay.data.set.id,label:$("rLabel").value});$("rLabelMsg").textContent="Kaydedildi";loadMotion()}catch(e){$("rLabelMsg").textContent=e.message}};

// ---------------- AI ----------------
function cmTable(cm,title,labels=["başarısız","başarılı"]){const t=el("table",{class:"cm"}),tot=cm.flat().reduce((a,b)=>a+b,0)||1;
  t.append(el("caption",{style:"caption-side:top;text-align:left;font-size:13px;color:#bccbc8"},title));
  const h=el("tr");h.append(el("th"),...labels.map(l=>el("th",{},"Tahmin: "+l)));t.append(h);
  cm.forEach((row,i)=>{const tr=el("tr");tr.append(el("th",{style:"text-align:right"},"Gerçek: "+labels[i]));
    row.forEach(v=>{const td=el("td",{class:"v",title:v+" set"},String(v));td.style.background="rgba(51,140,237,"+(0.12+0.78*v/tot).toFixed(2)+")";tr.append(td)});t.append(tr)});return t}
async function metrics(){try{const x=await api("/api/metrics?mode="+$("mode").value);$("metrics").textContent=x.warning||"";const g=$("metricGrid");g.replaceChildren();
  for(const[k,v]of Object.entries(x.models)){const box=el("div",{class:"ucard"});box.append(el("strong",{},EXN[k]||k));
    if(!v.random_forest){box.append(el("p",{},v.status));g.append(box);continue}
    box.append(el("p",{},"Eğitim: "+v.train_rows+" set / "+v.train_users+" kullanıcı · Test: "+v.test_rows+" set / "+v.test_users+" kullanıcı"));
    const t=el("table"),hr=el("tr");["Metrik","Random Forest","Baseline"].forEach(c=>hr.append(el("th",{},c)));t.append(hr);
    [["Accuracy","accuracy",1],["Balanced accuracy","balanced_accuracy",1],["F1-score","f1",1],["Brier (düşük iyi)","brier",0]].forEach(([n,key,pct])=>{const tr=el("tr");tr.append(el("td",{},n));
      for(const m of[v.random_forest,v.baseline])tr.append(el("td",{class:"num"},m[key]==null?"—":pct?(m[key]*100).toFixed(1)+"%":m[key].toFixed(3)));t.append(tr)});box.append(t);
    if(v.random_forest.confusion_matrix)box.append(cmTable(v.random_forest.confusion_matrix,"Confusion matrix · Random Forest"));
    if(v.baseline.confusion_matrix)box.append(cmTable(v.baseline.confusion_matrix,"Confusion matrix · Baseline"));g.append(box)}
  if(!Object.keys(x.models).length)$("metrics").textContent=x.warning||"Model eğitilmedi."}catch(e){$("metrics").textContent=e.message}}
$("mode").onchange=()=>{$("modeWarning").textContent=$("mode").value==="demo"?"Sentetik demo; gerçek sporcu doğruluğu veya güvenli antrenman reçetesi değildir.":"Keşifsel gerçek veri modeli; skor kalibre edilmiş olasılık veya güvenli antrenman reçetesi değildir.";$("result").textContent="";metrics()};
$("predict").onclick=async()=>{try{const x=await api("/api/predict",{mode:$("mode").value,user:$("user").value,exercise:$("exercise").value,target:Number($("target").value),rest:Number($("rest").value),set_index:Number($("idx").value)});$("result").textContent="Model başarı skoru: %"+(x.model_score*100).toFixed(1)+(x.mode==="demo"?" · SENTETİK DEMO":" · Keşifsel tahmin")+" · kesin performans veya reçete değildir"}catch(e){$("result").textContent=e.message}};
$("train").onclick=async()=>{const b=$("train");b.disabled=true;$("result").textContent="Eğitiliyor...";try{await api("/api/train",{mode:$("mode").value});$("result").textContent="Eğitim tamamlandı. Aşağıdaki sonuçları kontrol edin.";await metrics()}catch(e){$("result").textContent=e.message}finally{b.disabled=false}};
$("exercise").onchange=async()=>{try{const x=await api("/api/limits?user="+encodeURIComponent($("user").value)+"&exercise="+$("exercise").value);if(x.limits){$("lMin").value=x.limits.min_target;$("lMax").value=x.limits.max_target;$("lStep").value=x.limits.max_step_pct;$("lScore").value=x.limits.min_score}}catch(e){}};
$("recommend").onclick=async()=>{try{const x=await api("/api/recommend",{mode:$("mode").value,user:$("user").value,exercise:$("exercise").value,rest:Number($("rest").value),set_index:Number($("idx").value),
    min_target:Number($("lMin").value),max_target:Number($("lMax").value),max_step_pct:Number($("lStep").value),min_score:Number($("lScore").value),save:$("lSave").checked});
  const a=x.analysis,c=$("recCard");c.replaceChildren(el("strong",{},"Önerilen hedef: "+x.suggested_target+" "+x.unit+" (skor "+(x.suggested_score*100).toFixed(0)+"%)"));
  const dl=el("dl");[["Geçmiş set",a.sets],["Son hedef / gerçekleşen",a.last_target+" / "+a.last_actual],["Son "+a.recent_sets+" set başarı",(a.recent_success_rate*100).toFixed(0)+"%"],["Son setler ortalaması",a.recent_mean_actual],
    ["Eğilim (set başına)",a.trend_per_set==null?"—":(a.trend_per_set>0?"+":"")+a.trend_per_set],["Ort. dinlenme",a.mean_rest_s+" sn"],["Sınırlar",x.limits.min_target+"–"+x.limits.max_target+" · ±%"+x.limits.max_step_pct+" · skor ≥ "+x.limits.min_score]].forEach(([k,v])=>dl.append(el("dt",{},k),el("dd",{},v)));
  c.append(dl,el("p",{class:"warning"},x.note));
  const svg=$("recChart");svg.replaceChildren();const W=720,H=220,L=44,R=12,T=12,B=30,n=x.candidates.length,bw=(W-L-R)/n;const Y=axes(svg,W,H,L,R,T,B,100,"Aday hedef ("+x.unit+")","skor %");
  svg.append(s_("line",{x1:L,x2:W-R,y1:Y(x.limits.min_score*100),y2:Y(x.limits.min_score*100),stroke:"#f2ca7b","stroke-dasharray":"5 4"}));
  x.candidates.forEach((cd,i)=>{const h=cd.score*100;svg.append(s_("rect",{x:L+i*bw+2,y:Y(h),width:Math.max(2,bw-4),height:Y(0)-Y(h),fill:cd.target===x.suggested_target?"#b4d99b":"#338ced"}));
    if(n<=20||i%Math.ceil(n/20)===0)svg.append(s_("text",{x:L+i*bw+bw/2,y:H-B+14,"text-anchor":"middle",fill:"#acbab7","font-size":10},cd.target))})}catch(e){$("recCard").textContent=e.message}};
async function loadMotion(){try{const x=await api("/api/motion/metrics?source="+$("mSource").value),c=$("mCard");c.replaceChildren();
  c.append(el("p",{},"Etiketli set: "+(Object.entries(x.labelled_now||{}).map(([k,v])=>k+" "+v).join(", ")||"yok")+" · durum: "+(x.status||"—")));
  if(x.random_forest){c.append(el("p",{},"Ayrım: "+x.split+" · eğitim "+x.train_rows+" / test "+x.test_rows+" set · RF dengeli doğruluk %"+(x.random_forest.balanced_accuracy*100).toFixed(0)+" · baseline %"+(x.baseline.balanced_accuracy*100).toFixed(0)+" · F1(makro) "+x.random_forest.f1_macro));
    c.append(cmTable(x.random_forest.confusion_matrix,"Confusion matrix · Random Forest",x.labels));if(x.note)c.append(el("p",{class:"warning"},x.note))}}catch(e){$("mCard").textContent=e.message}}
$("mSource").onchange=loadMotion;$("mTrain").onclick=async()=>{try{await api("/api/motion/train",{source:$("mSource").value})}catch(e){$("mCard").textContent=e.message}loadMotion()};

// ---------------- start ----------------
pollLive();setInterval(pollLive,250);refresh();setInterval(refresh,3000);
loadUsers();loadHistUsers();loadCmpUsers();loadReplaySets();metrics();loadMotion();
setInterval(()=>{if(document.visibilityState==="visible")loadReplaySets(true)},15000);
requestAnimationFrame(frame);
