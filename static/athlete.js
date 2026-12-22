// Athlete page. Uses only /api/my/*: the server takes the athlete's id from the login session, so no id is sent from here.
import {Figure} from "./figure.js";
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard"},EXS=Object.keys(EXN),REP=new Set(["pushup","squat"]);
const unit=ex=>REP.has(ex)?"tekrar":"sn";
const SRC={real:"Gerçek kayıtlarım",bench:"Masaüstü sensör testi",synthetic:"Sentetik demo verisi"};
const NOTE={real:"Doğrulanmış sensör ve manuel kayıtlar.",bench:"Masaüstü test: el veya kartonla yapılan deneme, gerçek antrenman değildir.",synthetic:"Yapay veri: gerçek bir sporcunun kaydı değildir."};
const MODE={real:"real",bench:"bench",synthetic:"demo"};          // data group -> plan mode
const STATE={proposed:"Onayınızı bekliyor",active:"Devam ediyor",completed:"Tamamlandı",rejected:"Reddettiniz",cancelled:"İptal edildi"};
const LIM=[["min_target","En düşük hedef"],["max_target","En yüksek hedef"],["max_step_pct","En fazla değişim %"],["min_sets","En az set"],["max_sets","En çok set"],["min_rest_s","En az dinlenme sn"],["max_rest_s","En çok dinlenme sn"]];
async function api(path,body){
  const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  if(r.status===401){location.href="/login";throw Error("Oturum sona erdi")}
  const x=await r.json();if(!r.ok)throw Error(x.error||"İstek başarısız");return x;
}
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs))k==="onclick"?e.onclick=v:e.setAttribute(k,v);e.append(...kids.filter(k=>k!=null).map(k=>k instanceof Node?k:String(k)));return e}
const NS="http://www.w3.org/2000/svg";function s_(tag,a={},text){const e=document.createElementNS(NS,tag);for(const[k,v]of Object.entries(a))e.setAttribute(k,v);if(text!=null)e.textContent=text;return e}
const fmt=(v,d=1)=>v==null||Number.isNaN(Number(v))?"—":Number(v).toFixed(d);
const num=v=>v==null?"—":String(Math.round(v*10)/10);
const date=s=>new Date(s).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"});
function table(head,rows){const b=el("tbody",{},...rows.map(r=>el("tr",{},...r.map(c=>el("td",{},c)))));return el("table",{},el("thead",{},el("tr",{},...head.map(h=>el("th",{},h)))),b)}

// ---------------- Pages ----------------
const PAGES=["program","history","motion"];let page="program";
function route(){
  page=PAGES.includes(location.hash.slice(1))?location.hash.slice(1):"program";
  for(const p of PAGES)$("page-"+p).hidden=p!==page;
  document.querySelectorAll("nav a").forEach(a=>a.classList.toggle("active",a.dataset.page===page));
  if(page==="history")loadHistory();if(page==="motion"){fig.resize();loadSets()}
}
window.addEventListener("hashchange",route);
$("logout").onclick=async()=>{try{await api("/api/logout",{})}finally{location.href="/login"}};

// ---------------- Program, targets, approval ----------------
const DELIVERY={applied:"cihaza aktarıldı",shown:"cihazda gösteriliyor",queued:"cihazdaki set bitince aktarılacak",waiting:"cihaza henüz aktarılmadı",failed:"cihaz yanıt vermedi"};
function basisText(p){
  const by=new Map();for(const[e,b]of Object.entries(p.basis))by.set(b.note,[...(by.get(b.note)||[]),EXN[e]+(b.basis==="model"?` ≈ ${num(b.estimates[0].capacity)} ${unit(e)}`:"")]);
  return [...by].map(([note,ex])=>ex.join(", ")+": "+note).join(" | ");
}
function itemRows(p){return p.items.map(i=>[i.seq,EXN[i.exercise],i.set_no+"/"+i.set_total,num(i.target)+" "+unit(i.exercise),num(i.rest_s)+" sn",i.status==="pending"?"sırada":num(i.actual)+" "+unit(i.exercise),
  i.status==="met"?el("span",{class:"chip ok"},"tamamlandı"):i.status==="missed"?el("span",{class:"chip bad"},"tamamlanmadı"):"—"])}
const HEAD=["#","Egzersiz","Set","Hedef","Önce dinlenme","Sonuç","Durum"];
let lastPrograms="";
async function decide(id,decision){try{show((await api("/api/my/decide",{offer_id:id,decision})).programs)}catch(e){alertBox(e.message);loadPrograms()}}
function alertBox(t){$("offer").prepend(el("div",{class:"banner bad",role:"alert"},t))}
function show(ps){
  const key=JSON.stringify(ps);if(key===lastPrograms)return;lastPrograms=key;
  const box=$("offer");box.replaceChildren();
  for(const p of ps.filter(p=>["proposed","active"].includes(p.status)))for(const o of p.offers.filter(o=>o.status==="pending")){
    const c=el("div",{class:"card offer"},el("h3",{},o.kind==="program"?"Yeni antrenman programı onayınızı bekliyor":"Hedef değişikliği onayınızı bekliyor"),o.kind==="change"?el("p",{},o.reason):null);
    if(o.kind==="program")c.append(el("div",{class:"tablewrap"},table(HEAD.slice(0,5),itemRows(p).map(r=>r.slice(0,5)))),el("p",{class:"muted"},basisText(p)));
    else c.append(el("div",{class:"tablewrap"},table(["Egzersiz","Set","Eski hedef","Yeni hedef","Eski dinlenme","Yeni dinlenme"],o.changes.map(x=>[EXN[o.exercise],x.set_no,num(x.old_target),el("b",{},num(x.new_target)+" "+unit(o.exercise)),num(x.old_rest_s)+" sn",num(x.new_rest_s)+" sn"]))));
    c.append(el("p",{},el("button",{class:"btn",onclick:()=>decide(o.id,"accept")},"Kabul et")," ",el("button",{class:"btn ghost",onclick:()=>decide(o.id,"reject")},"Reddet")));
    if(o.kind==="change")c.append(el("p",{class:"muted"},"Reddederseniz önceki hedef geçerli kalır."));
    box.append(c);
  }
  const waiting=ps.some(p=>p.status==="proposed"),p=ps.find(p=>p.status==="active"),g=$("program");g.replaceChildren();
  $("progState").textContent=p?STATE[p.status]:waiting?"Onayınızı bekliyor":"Program yok";
  if(!p)g.append(el("p",{class:"muted"},waiting?"Program, yukarıda onayladığınızda başlar.":"Açık programınız yok. Aşağıdan sınırlarınızı girip yeni bir program isteyebilirsiniz."));
  else{
    const next=p.items.find(i=>i.status==="pending"),last=[...p.offers].reverse().find(o=>o.status==="accepted");
    if(p.status==="active"&&next)g.append(el("p",{class:"nextTarget"},"Sıradaki: ",el("strong",{},`${EXN[next.exercise]} · ${num(next.target)} ${unit(next.exercise)}`),` · önce ${num(next.rest_s)} sn dinlenme · İstasyon ${p.station_id}`+(last?" · "+DELIVERY[last.delivery]:"")));
    g.append(el("div",{class:"tablewrap"},table(HEAD,itemRows(p))),el("p",{class:"muted"},(p.mode==="demo"?"SENTETİK veriyle hazırlandı. ":p.mode==="bench"?"Masaüstü test verisiyle hazırlandı. ":"")+basisText(p)));
    const b=el("p",{},el("button",{class:"btn ghost",onclick:async()=>{try{await api("/api/my/cancel",{program_id:p.id})}catch(e){alertBox(e.message)}loadPrograms()}},"Programı iptal et"));
    if(last&&last.delivery==="failed")b.append(" ",el("button",{class:"btn ghost",onclick:async()=>{try{await api("/api/my/resend",{program_id:p.id})}catch(e){alertBox(e.message)}loadPrograms()}},"Cihaza yeniden gönder"));
    g.append(b);
  }
  const old=ps.filter(x=>!["active","proposed"].includes(x.status));
  $("oldPrograms").replaceChildren(old.length?el("div",{class:"tablewrap"},table(["Tarih","Durum","Egzersizler","Tamamlanan set"],old.map(x=>[date(x.created_at),STATE[x.status],[...new Set(x.items.map(i=>EXN[i.exercise]))].join(", "),x.items.filter(i=>i.status==="met").length+"/"+x.items.length]))):el("p",{class:"muted"},"Henüz yok."));
}
async function loadPrograms(){try{show((await api("/api/my/programs")).programs)}catch(e){$("progState").textContent=e.message}}
function limitTable(lim){
  const rows=EXS.map(e=>{const on=el("input",{type:"checkbox","data-use":e,"aria-label":EXN[e]+" programa eklensin"});on.checked=true;
    return [el("label",{class:"chk"},on,EXN[e]),...LIM.map(([k,n])=>{const i=el("input",{type:"number",class:"n",min:0,"data-ex":e,"data-k":k,"aria-label":EXN[e]+" "+n});i.value=lim[e][k];return i})]});
  $("limits").replaceChildren(table(["Egzersiz",...LIM.map(x=>x[1])],rows));
}
$("create").onclick=async()=>{
  const limits={};document.querySelectorAll("[data-use]").forEach(c=>{if(c.checked)limits[c.dataset.use]=Object.fromEntries([...document.querySelectorAll(`[data-ex="${c.dataset.use}"]`)].map(i=>[i.dataset.k,i.value===""?null:Number(i.value)]))});
  $("create").disabled=true;$("createMsg").textContent="Hesaplanıyor…";
  try{await api("/api/my/program",{station_id:Number($("pStation").value),mode:$("pMode").value,limits});$("createMsg").textContent="Program hazır. Yukarıdan onaylayın veya reddedin.";await loadPrograms();window.scrollTo({top:0,behavior:"smooth"})}
  catch(e){$("createMsg").textContent=e.message}finally{$("create").disabled=false}
};

// ---------------- History ----------------
async function loadHistory(){
  const src=$("hSource").value,ex=$("hExercise").value;$("srcNote").textContent=NOTE[src];
  try{
    const x=await api(`/api/my/history?source=${src}&exercise=${ex}`),S=x.summary[ex],u=" "+unit(ex);
    $("hKpis").replaceChildren(...[["Set",S.sets],["Ortalama",S.sets?num(S.mean_actual)+u:"—"],["En iyi",S.sets?num(S.best_actual)+u:"—"],["Hedef başarısı",S.sets?Math.round(S.success_rate*100)+"%":"—"]].map(([k,v])=>el("div",{class:"kpi"},el("span",{},k),el("strong",{},v))));
    drawChart(x.sets);
    $("sets").replaceChildren(x.sets.length?table(["Tarih","Set","Hedef","Sonuç","Tam / yarım","Mesafe","Tempo","Tutarlılık","Kesinti","Dinlenme"],[...x.sets].reverse().map(r=>{const m=r.metrics||{};
      return [date(r.recorded_at),r.set_index,num(r.target),num(r.actual)+u,REP.has(ex)&&m.full_reps!=null?m.full_reps+" / "+(m.half_reps??0):"—",m.rom_mean_cm!=null?fmt(m.rom_mean_cm)+" cm":"—",m.rep_time_mean_s!=null?fmt(m.rep_time_mean_s,2)+" sn":"—",m.consistency!=null?fmt(m.consistency,0):"—",!REP.has(ex)&&m.hold_breaks!=null?m.hold_breaks:"—",num(r.rest_before_s)+" sn"]})):el("p",{class:"muted"},"Bu kaynakta kayıt yok."));
    const c=(await api("/api/my/capacity?mode="+MODE[src])).exercises[ex],box=$("capacity");
    box.replaceChildren(el("p",{},c.estimate?el("strong",{},"≈ "+num(c.estimate.capacity)+u):"Tahmin yok",c.basis==="model"?` · ağaçların %10–%90 aralığı ${num(c.estimate.tree_p10)}–${num(c.estimate.tree_p90)}`:""),el("p",{class:"muted"},c.note));
  }catch(e){$("srcNote").textContent=e.message}
}
function drawChart(sets){
  const svg=$("chart"),W=720,H=260,L=40,R=12,T=12,B=28;svg.replaceChildren();
  if(!sets.length)return svg.append(s_("text",{x:W/2,y:H/2,"text-anchor":"middle",fill:"#7f919d","font-size":14},"Kayıt yok"));
  const n=sets.length,max=Math.max(...sets.flatMap(r=>[r.actual,r.target]))*1.1||1,X=i=>L+(n<2?(W-L-R)/2:i*(W-L-R)/(n-1)),Y=v=>T+(H-T-B)*(1-v/max);
  for(let k=0;k<=4;k++){const v=max*k/4;svg.append(s_("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#1c2a33"}),s_("text",{x:L-6,y:Y(v)+4,"text-anchor":"end",fill:"#7f919d","font-size":11},Math.round(v)))}
  const path=k=>sets.map((r,i)=>(i?"L":"M")+X(i).toFixed(1)+" "+Y(r[k]).toFixed(1)).join(" ");
  svg.append(s_("path",{d:path("target"),fill:"none",stroke:"#7f919d","stroke-width":2,"stroke-dasharray":"6 4"}),s_("path",{d:path("actual"),fill:"none",stroke:"#5ab0ff","stroke-width":2.2}));
  sets.forEach((r,i)=>{const c=s_("circle",{cx:X(i),cy:Y(r.actual),r:4,fill:r.actual>=r.target?"#5ab0ff":"#0d151b",stroke:"#5ab0ff","stroke-width":2});c.append(s_("title",{},`${date(r.recorded_at)} · hedef ${num(r.target)}, sonuç ${num(r.actual)}`));svg.append(c)});
  svg.append(s_("text",{x:L,y:H-6,fill:"#7f919d","font-size":11},"Eski → yeni setler"));
}
$("hSource").onchange=loadHistory;$("hExercise").onchange=loadHistory;

// ---------------- Motion analysis (replay) ----------------
const fig=new Figure($("rFig"),{accent:"#3fd0a0"}),rp={data:null,t:0,playing:false};
async function loadSets(){try{const x=await api("/api/my/replay/sets?source="+$("rSource").value);
  $("rSet").replaceChildren(...(x.sets.length?x.sets.map(s=>el("option",{value:s.id},`${date(s.recorded_at)} · ${EXN[s.exercise]||s.exercise} set ${s.set_index} · ${num(s.actual)}/${num(s.target)}`)):[el("option",{value:""},"Sensör örneği olan setiniz yok")]));await loadReplay()}catch(e){$("rInfo").textContent=e.message}}
async function loadReplay(){
  const id=$("rSet").value;rp.data=null;rp.playing=false;rp.t=0;$("rPlay").textContent="▶ Oynat";$("rChart").replaceChildren();$("rPhase").textContent="";
  if(!id){$("rInfo").textContent="Hareket analizi, ESP32 ile yapılmış ve hesabınıza kaydedilmiş bir set gerektirir.";return}
  try{const x=rp.data=await api("/api/my/replay?set_id="+id),m=x.metrics||{},ex=x.set.exercise;
    const rows=REP.has(ex)?[["Tam tekrar",m.full_reps??x.set.actual],["Yarım tekrar",m.half_reps??"—"],["Ortalama hareket mesafesi",m.rom_mean_cm!=null?fmt(m.rom_mean_cm)+" cm":"—"],["Tekrar süresi",m.rep_time_mean_s!=null?fmt(m.rep_time_mean_s,2)+" sn":"—"],["Tutarlılık (0-100)",fmt(m.consistency,0)]]
      :[["En uzun tutuş",num(x.set.actual)+" sn"],["Toplam pozisyon",fmt(m.hold_total_s)+" sn"],["Pozisyon kesintisi",m.hold_breaks??"—"],["Pozisyon oynaması",m.hold_stability_cm!=null?fmt(m.hold_stability_cm)+" cm":"—"]];
    $("rInfo").replaceChildren(el("dl",{},...rows.flatMap(([k,v])=>[el("dt",{},k),el("dd",{},v)])));
    const S=x.samples,W=720,H=240,L=40,R=12,T=12,B=26,max=Math.max(...S.map(s=>s[1]).filter(v=>v!=null),...(x.cal||[]))*1.1||1;rp.dur=S[S.length-1][0]||1;
    const X=rp.X=t=>L+t/rp.dur*(W-L-R),Y=v=>T+(H-T-B)*(1-v/max),svg=$("rChart");
    for(let k=0;k<=4;k++){const v=max*k/4;svg.append(s_("line",{x1:L,x2:W-R,y1:Y(v),y2:Y(v),stroke:"#1c2a33"}),s_("text",{x:L-6,y:Y(v)+4,"text-anchor":"end",fill:"#7f919d","font-size":11},Math.round(v)))}
    let d="",pen=false;for(const[t,v]of S){if(v==null){pen=false;continue}d+=(pen?"L":"M")+X(t).toFixed(1)+" "+Y(v).toFixed(1);pen=true}
    svg.append(s_("path",{d,fill:"none",stroke:"#3fd0a0","stroke-width":1.8}),s_("text",{x:L,y:H-6,fill:"#7f919d","font-size":11},`Mesafe (cm) · ${fmt(rp.dur)} sn`));
    rp.head=s_("line",{x1:L,x2:L,y1:T,y2:H-B,stroke:"#fff"});svg.append(rp.head)}catch(e){$("rInfo").textContent=e.message}
}
let prev=performance.now();
function frame(now){
  const dt=Math.max(0,Math.min(.1,(now-prev)/1000));prev=now;const x=rp.data;
  if(page==="motion"&&x){
    if(rp.playing){rp.t+=dt;if(rp.t>=rp.dur){rp.t=rp.dur;rp.playing=false;$("rPlay").textContent="▶ Tekrar oynat"}$("rSeek").value=rp.t/rp.dur*1000}
    let i=x.samples.findIndex(s=>s[0]>=rp.t);if(i<0)i=x.samples.length-1;const d=x.samples[i][1];
    fig.setMeasurement(x.set.exercise,d,x.cal,d!=null);fig.frame(dt);rp.head.setAttribute("x1",rp.X(rp.t));rp.head.setAttribute("x2",rp.X(rp.t));
    $("rPhase").textContent=fmt(rp.t)+" sn · "+(d==null?"geçersiz ölçüm":fmt(d)+" cm");
  }
  requestAnimationFrame(frame);
}
$("rPlay").onclick=()=>{if(!rp.data)return;if(rp.t>=rp.dur)rp.t=0;rp.playing=!rp.playing;$("rPlay").textContent=rp.playing?"⏸ Duraklat":"▶ Oynat"};
$("rSeek").oninput=()=>{if(rp.data)rp.t=$("rSeek").value/1000*rp.dur};$("rSource").onchange=loadSets;$("rSet").onchange=loadReplay;
window.addEventListener("resize",()=>fig.resize());

// ---------------- Start ----------------
(async()=>{
  const x=await api("/api/my/info"),have=["real","bench","synthetic"].filter(k=>x.sets[k]);
  $("who").textContent=(x.name?x.name+" · ":"")+x.user_id;
  const groups=have.length?have:["bench"];                       // no record yet: start with desk tests
  $("hSource").replaceChildren(...groups.map(k=>el("option",{value:k},SRC[k])));
  $("pMode").replaceChildren(...groups.map(k=>el("option",{value:MODE[k]},SRC[k]+` (${x.sets[k]} set)`)));
  $("hExercise").replaceChildren(...EXS.map(e=>el("option",{value:e},EXN[e])));
  limitTable(x.limits);await loadPrograms();route();requestAnimationFrame(frame);
  setInterval(()=>{if(document.visibilityState==="visible"&&page==="program")loadPrograms()},3000);
})().catch(e=>{$("progState").textContent=e.message});
