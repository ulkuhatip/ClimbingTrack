// Coach panel: training plans, capacity regressor metrics, login accounts. The server checks the coach role on every call.
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard"},REP=new Set(["pushup","squat"]);
const unit=ex=>REP.has(ex)?"tekrar":"sn";
const STATE={proposed:"Sporcu onayı bekliyor",active:"Devam ediyor",completed:"Tamamlandı",rejected:"Sporcu reddetti",cancelled:"İptal edildi"};
const OFFER={pending:"sporcu onayı bekliyor",accepted:"onaylandı",rejected:"reddedildi",superseded:"geçersiz oldu"};
const DELIVERY={applied:"cihaza aktarıldı",shown:"cihazda gösterildi",queued:"set bitince aktarılacak",waiting:"cihaza ulaşmadı",failed:"cihaz yanıt vermedi"};
const LIM=[["min_target","En düşük hedef"],["max_target","En yüksek hedef"],["max_step_pct","En fazla değişim %"],["min_sets","En az set"],["max_sets","En çok set"],["min_rest_s","En az dinlenme sn"],["max_rest_s","En çok dinlenme sn"]];
async function api(path,body){const r=await fetch(path,body?{method:"POST",headers:{"Content-Type":"application/json"},body:JSON.stringify(body)}:{});
  if(r.status===401){location.href="/login";throw Error("Oturum sona erdi")}const x=await r.json();if(!r.ok)throw Error(x.error||"İstek başarısız");return x}
function el(tag,attrs={},...kids){const e=document.createElement(tag);for(const[k,v]of Object.entries(attrs))k==="onclick"?e.onclick=v:e.setAttribute(k,v);e.append(...kids.filter(k=>k!=null).map(k=>k instanceof Node?k:String(k)));return e}
const num=v=>v==null?"—":String(Math.round(v*10)/10);
const date=s=>s?new Date(s).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"}):"—";
function table(head,rows){return el("table",{},el("thead",{},el("tr",{},...head.map(h=>el("th",{},h)))),el("tbody",{},...rows.map(r=>el("tr",{},...r.map(c=>el("td",{},c))))))}
$("logout").onclick=async()=>{try{await api("/api/logout",{})}finally{location.href="/login"}};

// ---------------- Plans ----------------
async function loadUsers(){
  const mode=$("plMode").value,prev=$("plUser").value;
  try{
    const hist=(await api("/api/history/users?source="+{demo:"synthetic",bench:"bench",real:"real"}[mode])).users,all=new Map(hist.map(u=>[u.user_id,u]));
    if(mode==="demo"){const p=hist.filter(u=>u.user_id.startsWith("P"));all.clear();(p.length?p:hist).forEach(u=>all.set(u.user_id,u))}
    else for(const u of (await api("/api/users")).users)if(!all.has(u.user_id))all.set(u.user_id,{...u,sets:0});
    $("plUser").replaceChildren(...(all.size?[...all.values()].map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:"")+` (${u.sets} set)`)):[el("option",{value:""},"Sporcu yok")]));
    if(all.has(prev))$("plUser").value=prev;await loadLimits();
  }catch(e){$("plMsg").textContent=e.message}
}
async function loadLimits(){
  const u=$("plUser").value;if(!u)return $("plLimits").replaceChildren();
  const lim=(await api("/api/plans/limits?user="+encodeURIComponent(u))).limits;
  $("plLimits").replaceChildren(table(["Egzersiz",...LIM.map(x=>x[1])],Object.keys(EXN).map(e=>{const on=el("input",{type:"checkbox","data-use":e,"aria-label":EXN[e]+" programa eklensin"});on.checked=true;
    return [el("label",{class:"chk"},on,EXN[e]),...LIM.map(([k,n])=>{const i=el("input",{type:"number",class:"n",min:0,"data-ex":e,"data-k":k,"aria-label":EXN[e]+" "+n});i.value=lim[e][k];return i})]})));
}
$("plMode").onchange=loadUsers;$("plUser").onchange=()=>loadLimits().catch(e=>{$("plMsg").textContent=e.message});
$("plCreate").onclick=async()=>{
  const limits={},box=$("plLimits");box.querySelectorAll("[data-use]").forEach(c=>{if(c.checked)limits[c.dataset.use]=Object.fromEntries([...box.querySelectorAll(`[data-ex="${c.dataset.use}"]`)].map(i=>[i.dataset.k,i.value===""?null:Number(i.value)]))});
  $("plCreate").disabled=true;$("plMsg").textContent="Hesaplanıyor…";
  try{const p=await api("/api/plans",{user:$("plUser").value,station_id:Number($("plStation").value),mode:$("plMode").value,limits});$("plMsg").textContent=`Program ${p.id} hazır, ${p.user_id} onayı bekleniyor.`;await loadPlans()}
  catch(e){$("plMsg").textContent=e.message}finally{$("plCreate").disabled=false}
};
let last="";
async function act(path,id){try{await api(path,{program_id:id})}catch(e){$("plMsg").textContent=e.message}loadPlans()}
function basisText(p){const by=new Map();for(const[e,b]of Object.entries(p.basis))by.set(b.note,[...(by.get(b.note)||[]),EXN[e]]);return [...by].map(([n,ex])=>ex.join(", ")+": "+n).join(" | ")}
async function loadPlans(){
  try{
    const ps=(await api("/api/plans")).programs,key=JSON.stringify(ps);if(key===last)return;last=key;
    const open=new Set([...document.querySelectorAll(".plan details[open]")].map(d=>d.dataset.id));
    $("plList").replaceChildren(...(ps.length?ps.map(p=>{
      const c=el("div",{class:"card plan"},el("div",{class:"chead"},el("h3",{},`Program ${p.id} · ${p.name?p.name+" · ":""}${p.user_id} · İstasyon ${p.station_id}`),
        el("span",{},el("span",{class:"tag"+(p.mode==="real"?" real":p.mode==="bench"?" warn":"")},{demo:"SENTETİK",bench:"MASAÜSTÜ TEST",real:"GERÇEK"}[p.mode])," ",el("span",{class:"chip"+(p.status==="active"?" run":p.status==="proposed"?" rest":"")},STATE[p.status]))));
      c.append(el("div",{class:"tablewrap"},table(["#","Egzersiz","Set","Hedef","Dinlenme","Tahmini kapasite","Başarı skoru","Sonuç"],p.items.map(i=>{const b=p.basis[i.exercise],s=b.items.find(x=>x.set_no===i.set_no)||{};
        return [i.seq,EXN[i.exercise],i.set_no+"/"+i.set_total,num(i.target)+" "+unit(i.exercise),num(i.rest_s)+" sn",s.estimate?num(s.estimate.capacity)+(b.basis==="model"?"":" (kural)"):"—",s.score==null?"—":Math.round(s.score*100)+"%",
          i.status==="pending"?"sırada":el("span",{class:"chip "+(i.status==="met"?"ok":"bad")},num(i.actual)+" "+unit(i.exercise))]}))));
      c.append(el("p",{class:"muted"},basisText(p)));
      const d=el("details",{"data-id":p.id},el("summary",{},"Hedef değişiklikleri ve onaylar"),el("div",{class:"tablewrap"},table(["Zaman","Öneri","Hedef","Neden","Karar","Nereden","Cihaz"],p.offers.map(o=>[date(o.decided_at||o.created_at),{program:"Yeni program",change:"Hedef değişikliği",next:"Sonraki set"}[o.kind],
        o.kind==="change"?o.changes.map(x=>`set ${x.set_no}: ${num(x.old_target)} → ${num(x.new_target)}`).join(", "):`${EXN[o.exercise]} ${num(o.target)} ${unit(o.exercise)}`,o.reason,o.kind==="next"?"önceden onaylı":OFFER[o.status],{web:"web",device:"cihaz"}[o.via]||"—",DELIVERY[o.delivery]]))));
      d.open=open.has(String(p.id));c.append(d);
      if(["proposed","active"].includes(p.status))c.append(el("p",{},el("button",{class:"btn ghost",onclick:()=>act("/api/plans/cancel",p.id)},"İptal et")," ",el("button",{class:"btn ghost",onclick:()=>act("/api/plans/resend",p.id)},"Cihaza yeniden gönder")));
      return c}):[el("div",{class:"card muted"},"Henüz program yok.")]));
  }catch(e){$("plMsg").textContent=e.message}
}

// ---------------- Capacity regressor (Model Lab) ----------------
const BASE={random_forest:"Random Forest Regressor",baseline_last3:"Baseline: son 3 set ortalaması",baseline_previous:"Baseline: önceki set",baseline_mean:"Baseline: genel ortalama"};
async function loadCapacity(){
  try{
    const x=await api("/api/capacity/metrics?mode="+$("labMode").value),ms=Object.entries(x.models);
    $("capNote").textContent=ms.length?x.warning+" "+x.split+".":"Kapasite modeli bu veri için eğitilmedi.";
    $("capGrid").replaceChildren(...ms.map(([ex,m])=>{const c=el("div",{class:"card"},el("h3",{},EXN[ex]));
      if(m.status!=="trained"){c.append(el("p",{class:"muted"},`Yetersiz veri: ${m.rows}/${m.need_rows} set, ${m.users}/${m.need_users} sporcu. Model yok, kişisel tahmin üretilmez.`));return c}
      const u=" "+m.unit;c.append(el("p",{class:"muted"},`Eğitim ${m.train_rows} set / ${m.train_users} sporcu · Test ${m.test_rows} set / ${m.test_users} sporcu`),
        table(["Yöntem","MAE","RMSE","5 katlı MAE"],Object.entries(BASE).map(([k,n])=>[k==="random_forest"?el("b",{},n):n,m[k].mae.toFixed(2)+u,m[k].rmse.toFixed(2)+u,m.cv5[k].mae_mean.toFixed(2)+" ± "+m.cv5[k].mae_std.toFixed(2)])),
        el("p",{class:"muted"},m.beats_baseline?"Tüm baseline'lardan iyi: planlamada kullanılır.":"Baseline'dan iyi değil: planlamada kullanılmaz."),
        el("p",{class:"muted"},"En etkili girdiler: "+m.importance.slice(0,4).map(([k,v])=>x.labels[k]+" %"+Math.round(v*100)).join(", ")));return c}));
  }catch(e){$("capNote").textContent=e.message}
}
$("labMode").addEventListener("change",loadCapacity);
$("capTrain").onclick=async()=>{const b=$("capTrain");b.disabled=true;$("capNote").textContent="Eğitiliyor…";try{await api("/api/capacity/train",{mode:$("labMode").value});await loadCapacity()}catch(e){$("capNote").textContent=e.message}finally{b.disabled=false}};

// ---------------- Accounts ----------------
async function loadAccounts(){
  try{const x=await api("/api/accounts");$("accounts").replaceChildren(...x.accounts.map(a=>el("tr",{},el("td",{},a.username),el("td",{},a.role==="coach"?"Antrenör":"Sporcu"),el("td",{},(a.user_id||"—")+(a.name?" · "+a.name:"")),
    el("td",{},el("button",{class:"btn ghost",onclick:async ev=>{const b=ev.currentTarget;if(b.dataset.sure!=="1"){b.dataset.sure="1";b.textContent="Silmek için tekrar basın";return}try{await api("/api/accounts/remove",{username:a.username})}catch(e){$("accMsg").textContent=e.message}loadAccounts()}},"Sil")))))}
  catch(e){$("accMsg").textContent=e.message}
}
$("accForm").onsubmit=async ev=>{ev.preventDefault();const role=$("accRole").value;
  try{const x=await api("/api/accounts",{username:$("accName").value,password:$("accPass").value,role,user_id:role==="athlete"?$("accUser").value:null});$("accMsg").textContent="Kaydedildi: "+x.account.username;$("accForm").reset();loadAccounts()}catch(e){$("accMsg").textContent=e.message}};

function onPage(){const p=location.hash.slice(1);if(p==="plans"){loadUsers();loadPlans()}if(p==="lab")loadCapacity();if(p==="athletes")loadAccounts()}
window.addEventListener("hashchange",onPage);onPage();
setInterval(()=>{if(document.visibilityState==="visible"&&location.hash==="#plans")loadPlans()},3000);
