// Training Plans & Capacity Regressor UI (shared ES module for both coach and athlete roles).
// Imported by dashboard.js so authentication, routing, and API error handling stay unified.
const $=id=>document.getElementById(id);
const EXN={pushup:"Şınav",squat:"Squat",plank:"Plank",hang:"Hangboard"},EXS=Object.keys(EXN),REP=new Set(["pushup","squat"]);
const unit=ex=>REP.has(ex)?"tekrar":"sn";
const STATE={proposed:"Sporcu onayı bekliyor",active:"Devam ediyor",completed:"Tamamlandı",rejected:"Sporcu reddetti",cancelled:"İptal edildi"};
const OFFER={pending:"sporcu onayı bekliyor",accepted:"onaylandı",rejected:"reddedildi",superseded:"geçersiz oldu"};
const DELIVERY={applied:"cihaza aktarıldı",shown:"cihazda gösterildi",queued:"set bitince aktarılacak",waiting:"cihaza ulaşmadı",failed:"cihaz yanıt vermedi"};
const BASE={random_forest:"Random Forest Regressor",baseline_last3:"Baseline: son 3 set ortalaması",baseline_previous:"Baseline: önceki set",baseline_mean:"Baseline: genel ortalama"};
const LIM=[["min_target","En düşük hedef"],["max_target","En yüksek hedef"],["max_step_pct","En fazla değişim %"],["min_sets","En az set"],["max_sets","En çok set"],["min_rest_s","En az dinlenme sn"],["max_rest_s","En çok dinlenme sn"]];
function el(tag,attrs={},...kids){
  const e=document.createElement(tag);
  for(const[k,v]of Object.entries(attrs))k==="onclick"?e.onclick=v:e.setAttribute(k,v);
  e.append(...kids.filter(k=>k!=null).map(k=>k instanceof Node?k:String(k)));
  return e;
}
const num=v=>v==null?"—":String(Math.round(v*10)/10);
const date=s=>s?new Date(s).toLocaleString("tr-TR",{dateStyle:"short",timeStyle:"short"}):"—";
function table(head,rows){return el("table",{},el("thead",{},el("tr",{},...head.map(h=>el("th",{},h)))),el("tbody",{},...rows.map(r=>el("tr",{},...r.map(c=>el("td",{},c))))))}

let ctx=null,lastKey="",inited=false;
const activeUser=()=>ctx.isAthlete()?ctx.getAuth().user_id:$("plUser").value;

function basisText(p){
  const by=new Map();
  for(const[e,b]of Object.entries(p.basis)){
    const label=EXN[e]+(b.basis==="model"&&b.estimates?.[0]?` ≈ ${num(b.estimates[0].capacity)} ${unit(e)}`:"");
    by.set(b.note,[...(by.get(b.note)||[]),label]);
  }
  return [...by].map(([n,ex])=>ex.join(", ")+": "+n).join(" | ");
}

async function loadUsersAndLimits(){
  if(!ctx)return;
  if(ctx.isAthlete()){
    await Promise.all([loadLimits(),loadCapSummary()]);
    return;
  }
  const mode=$("plMode").value,prev=$("plUser").value;
  try{
    const hist=(await ctx.api("/api/history/users?source="+{demo:"synthetic",bench:"bench",real:"real"}[mode])).users;
    const all=new Map(hist.map(u=>[u.user_id,u]));
    if(mode==="demo"){
      const p=hist.filter(u=>u.user_id.startsWith("P"));
      all.clear();(p.length?p:hist).forEach(u=>all.set(u.user_id,u));
    }else{
      for(const u of (await ctx.api("/api/users")).users)if(!all.has(u.user_id))all.set(u.user_id,{...u,sets:0});
    }
    $("plUser").replaceChildren(...(all.size?[...all.values()].map(u=>el("option",{value:u.user_id},u.user_id+(u.name?" · "+u.name:"")+` (${u.sets} set)`)):[el("option",{value:""},"Sporcu yok")]));
    if(all.has(prev))$("plUser").value=prev;
    await Promise.all([loadLimits(),loadCapSummary()]);
  }catch(e){$("plMsg").textContent=e.message}
}

async function loadLimits(){
  const u=activeUser();if(!u)return $("plLimits").replaceChildren();
  const q=ctx.isAthlete()?"":"?user="+encodeURIComponent(u);
  const lim=(await ctx.api("/api/plans/limits"+q)).limits;
  $("plLimits").replaceChildren(table(["Egzersiz",...LIM.map(x=>x[1])],EXS.map(e=>{
    const on=el("input",{type:"checkbox","data-use":e,"aria-label":EXN[e]+" programa eklensin"});on.checked=true;
    return [el("label",{class:"chk"},on,EXN[e]),...LIM.map(([k,n])=>{
      const i=el("input",{type:"number",class:"n",min:0,"data-ex":e,"data-k":k,"aria-label":EXN[e]+" "+n});
      i.value=lim[e][k];return i;
    })];
  })));
}

async function loadCapSummary(){
  const u=activeUser(),mode=$("plMode").value,grid=$("plCapGrid"),note=$("plCapNote");
  if(!u){grid.replaceChildren();note.textContent="";return}
  try{
    const q=ctx.isAthlete()?`?mode=${mode}`:`?user=${encodeURIComponent(u)}&mode=${mode}`;
    const x=await ctx.api("/api/capacity"+q);
    note.textContent=mode==="demo"?"Sentetik demo kapasite modeli (P00–P39)":mode==="bench"?"Masaüstü test verisi (kural tabanlı)":"Gerçek veri modeli";
    grid.replaceChildren(...EXS.map(ex=>{
      const c=x.exercises[ex],u_=unit(ex);
      const tagCls=c.basis==="model"?"real":c.basis==="rule"?"warn":"";
      const tagTxt=c.basis==="model"?"MODEL":c.basis==="rule"?"KURAL":"YOK";
      const est=c.estimate?`≈ ${num(c.estimate.capacity)} ${u_}`:"—";
      const range=c.basis==="model"&&c.estimate?.tree_p10!=null?`Ağaç %10–%90: ${num(c.estimate.tree_p10)}–${num(c.estimate.tree_p90)} ${u_}`:`Geçmiş: ${c.n_history} set`;
      return el("div",{class:"src"},el("span",{class:"tag "+tagCls},EXN[ex]+" · "+tagTxt),el("b",{},est),el("small",{},range),el("small",{},c.note));
    }));
  }catch(e){note.textContent=e.message;grid.replaceChildren()}
}

async function act(path,id){
  try{await ctx.api(path,{program_id:id})}catch(e){$("plMsg").textContent=e.message}
  await loadPlans(true);
}
async function decide(offerId,decision){
  try{
    const res=await ctx.api("/api/plans/decide",{offer_id:offerId,decision});
    renderPrograms(res.programs,true);
  }catch(e){
    $("plMsg").textContent=e.message;
    await loadPlans(true);
  }
}

function renderOffers(ps){
  const box=$("plOffers");if(!box)return;
  if(!ctx.isAthlete()){box.replaceChildren();return}
  const cards=[];
  for(const p of ps.filter(p=>["proposed","active"].includes(p.status))){
    for(const o of p.offers.filter(o=>o.status==="pending")){
      const c=el("div",{class:"card offer"},
        el("h3",{},o.kind==="program"?"Yeni antrenman programı onayınızı bekliyor":"Hedef değişikliği onayınızı bekliyor"),
        o.kind==="change"?el("p",{},o.reason):null);
      if(o.kind==="program"){
        c.append(el("div",{class:"tablewrap"},table(["#","Egzersiz","Set","Hedef","Önce dinlenme"],
          p.items.map(i=>[i.seq,EXN[i.exercise],i.set_no+"/"+i.set_total,num(i.target)+" "+unit(i.exercise),num(i.rest_s)+" sn"]))),
          el("p",{class:"muted"},basisText(p)));
      }else{
        c.append(el("div",{class:"tablewrap"},table(["Egzersiz","Set","Eski hedef","Yeni hedef","Eski dinlenme","Yeni dinlenme"],
          o.changes.map(x=>[EXN[o.exercise],x.set_no,num(x.old_target),el("b",{},num(x.new_target)+" "+unit(o.exercise)),num(x.old_rest_s)+" sn",num(x.new_rest_s)+" sn"]))));
      }
      c.append(el("p",{},el("button",{class:"btn",onclick:()=>decide(o.id,"accept")},"Kabul et")," ",
        el("button",{class:"btn ghost",onclick:()=>decide(o.id,"reject")},"Reddet")));
      if(o.kind==="change")c.append(el("p",{class:"muted"},"Reddederseniz önceki hedef geçerli kalır."));
      cards.push(c);
    }
  }
  box.replaceChildren(...cards);
}

function renderPrograms(ps,force=false){
  const key=JSON.stringify(ps);
  if(!force&&key===lastKey)return;
  lastKey=key;
  renderOffers(ps);
  const open=new Set([...document.querySelectorAll(".plan details[open]")].map(d=>d.dataset.id));
  $("plList").replaceChildren(...(ps.length?ps.map(p=>{
    const c=el("div",{class:"card plan"},
      el("div",{class:"chead"},
        el("h3",{},`Program ${p.id} · ${p.name?p.name+" · ":""}${p.user_id} · İstasyon ${p.station_id}`),
        el("span",{},
          el("span",{class:"tag"+(p.mode==="real"?" real":p.mode==="bench"?" warn":"")},{demo:"SENTETİK",bench:"MASAÜSTÜ TEST",real:"GERÇEK"}[p.mode]),
          " ",
          el("span",{class:"chip"+(p.status==="active"?" run":p.status==="proposed"?" rest":"")},STATE[p.status]))));
    const next=p.status==="active"?p.items.find(i=>i.status==="pending"):null;
    const lastOffer=[...p.offers].reverse().find(o=>o.status==="accepted");
    if(next)c.append(el("p",{class:"nextTarget"},"Sıradaki: ",el("strong",{},`${EXN[next.exercise]} · ${num(next.target)} ${unit(next.exercise)}`),` · önce ${num(next.rest_s)} sn dinlenme · İstasyon ${p.station_id}`+(lastOffer?" · "+DELIVERY[lastOffer.delivery]:"")));
    c.append(el("div",{class:"tablewrap"},table(["#","Egzersiz","Set","Hedef","Dinlenme","Tahmini kapasite","Başarı skoru","Sonuç"],
      p.items.map(i=>{
        const b=p.basis[i.exercise],s=b?.items?.find(x=>x.set_no===i.set_no)||{};
        return [i.seq,EXN[i.exercise],i.set_no+"/"+i.set_total,num(i.target)+" "+unit(i.exercise),num(i.rest_s)+" sn",
          s.estimate?num(s.estimate.capacity)+(b.basis==="model"?"":" (kural)"):"—",
          s.score==null?"—":Math.round(s.score*100)+"%",
          i.status==="pending"?"sırada":el("span",{class:"chip "+(i.status==="met"?"ok":"bad")},num(i.actual)+" "+unit(i.exercise))];
      }))));
    c.append(el("p",{class:"muted"},basisText(p)));
    const d=el("details",{"data-id":p.id},el("summary",{},"Hedef değişiklikleri ve onaylar"),
      el("div",{class:"tablewrap"},table(["Zaman","Öneri","Hedef","Neden","Karar","Nereden","Cihaz"],
        p.offers.map(o=>[date(o.decided_at||o.created_at),{program:"Yeni program",change:"Hedef değişikliği",next:"Sonraki set"}[o.kind],
          o.kind==="change"?o.changes.map(x=>`set ${x.set_no}: ${num(x.old_target)} → ${num(x.new_target)}`).join(", "):`${EXN[o.exercise]} ${num(o.target)} ${unit(o.exercise)}`,
          o.reason,o.kind==="next"?"önceden onaylı":OFFER[o.status],{web:"web",device:"cihaz"}[o.via]||"—",DELIVERY[o.delivery]]))));
    d.open=open.has(String(p.id));c.append(d);
    if(["proposed","active"].includes(p.status)){
      c.append(el("p",{},el("button",{class:"btn ghost",onclick:()=>act("/api/plans/cancel",p.id)},"İptal et")," ",
        el("button",{class:"btn ghost",onclick:()=>act("/api/plans/resend",p.id)},"Cihaza yeniden gönder")));
    }
    return c;
  }):[el("div",{class:"card muted"},"Henüz program yok.")]));
}

async function loadPlans(force=false){
  if(!ctx)return;
  try{
    const x=await ctx.api("/api/plans");
    renderPrograms(x.programs,force);
  }catch(e){$("plMsg").textContent=e.message}
}

export async function loadCapacity(){
  if(!ctx||!ctx.isCoach())return;
  try{
    const x=await ctx.api("/api/capacity/metrics?mode="+$("labMode").value),ms=Object.entries(x.models||{});
    $("capNote").textContent=ms.length?x.warning+" "+x.split+".":"Kapasite modeli bu veri için eğitilmedi.";
    $("capGrid").replaceChildren(...ms.map(([ex,m])=>{
      const c=el("div",{class:"card"},el("h3",{},EXN[ex]));
      if(m.status!=="trained"){
        c.append(el("p",{class:"muted"},`Yetersiz veri: ${m.rows}/${m.need_rows} set, ${m.users}/${m.need_users} sporcu. Model yok, kişisel tahmin üretilmez.`));
        return c;
      }
      const u=" "+m.unit;
      c.append(el("p",{class:"muted"},`Eğitim ${m.train_rows} set / ${m.train_users} sporcu · Test ${m.test_rows} set / ${m.test_users} sporcu`),
        table(["Yöntem","MAE","RMSE","5 katlı MAE"],Object.entries(BASE).map(([k,n])=>[
          k==="random_forest"?el("b",{},n):n,
          m[k].mae.toFixed(2)+u,
          m[k].rmse.toFixed(2)+u,
          m.cv5[k].mae_mean.toFixed(2)+" ± "+m.cv5[k].mae_std.toFixed(2)])),
        el("p",{class:"muted"},m.beats_baseline?"Tüm baseline'lardan iyi: planlamada kullanılır.":"Baseline'dan iyi değil: planlamada kullanılmaz."),
        el("p",{class:"muted"},"En etkili girdiler: "+m.importance.slice(0,4).map(([k,v])=>x.labels[k]+" %"+Math.round(v*100)).join(", ")));
      return c;
    }));
  }catch(e){$("capNote").textContent=e.message}
}

export function initPlans(options){
  ctx=options;
  if(inited)return;
  inited=true;
  $("plMode").onchange=()=>loadUsersAndLimits();
  $("plUser").onchange=()=>Promise.all([loadLimits(),loadCapSummary()]).catch(e=>{$("plMsg").textContent=e.message});
  $("plCreate").onclick=async()=>{
    const limits={},box=$("plLimits");
    box.querySelectorAll("[data-use]").forEach(c=>{
      if(c.checked)limits[c.dataset.use]=Object.fromEntries([...box.querySelectorAll(`[data-ex="${c.dataset.use}"]`)].map(i=>[i.dataset.k,i.value===""?null:Number(i.value)]));
    });
    const body={station_id:Number($("plStation").value),mode:$("plMode").value,limits};
    if(ctx.isCoach())body.user=$("plUser").value;
    $("plCreate").disabled=true;$("plMsg").textContent="Hesaplanıyor…";
    try{
      const p=await ctx.api("/api/plans",body);
      $("plMsg").textContent=ctx.isAthlete()?`Program ${p.id} hazır. Yukarıdan onaylayın veya reddedin.`:`Program ${p.id} hazır, ${p.user_id} onayı bekleniyor.`;
      await loadPlans(true);
    }catch(e){$("plMsg").textContent=e.message}finally{$("plCreate").disabled=false}
  };
  $("labMode").addEventListener("change",()=>loadCapacity());
  $("capTrain").onclick=async()=>{
    const b=$("capTrain");b.disabled=true;$("capNote").textContent="Eğitiliyor…";
    try{await ctx.api("/api/capacity/train",{mode:$("labMode").value});await loadCapacity()}
    catch(e){$("capNote").textContent=e.message}finally{b.disabled=false}
  };
}

export async function loadPlansPage(){
  await Promise.all([loadUsersAndLimits(),loadPlans(true)]);
}
export function pollPlans(){
  return loadPlans(false);
}
export function resetPlans(){
  lastKey="";
  if($("plOffers"))$("plOffers").replaceChildren();
  if($("plList"))$("plList").replaceChildren();
  if($("plCapGrid"))$("plCapGrid").replaceChildren();
  if($("plCapNote"))$("plCapNote").textContent="";
  if($("plMsg"))$("plMsg").textContent="";
}
