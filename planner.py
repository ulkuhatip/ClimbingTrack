"""Personal training programs and the target hand-off to the ESP32.

TWO FLOWS (column programs.flow):
- 'coach' (current workflow, see the end of this file): after a workout session the AI proposes the next program
  (sets / reps or hold time / rest per exercise) from the athlete's latest results -> the coach may edit it -> the coach
  approves -> the program is stored and sent to the ESP32 with one PROG command at the athlete's next RFID login.
- 'offer' (earlier flow, kept for compatibility and its tests): athlete approval and per-set OFFER/APPLY commands.

Flow:  create_program (proposed) -> athlete accepts on the web or on the device -> active
       -> device gets APPLY for the first set -> set arrives -> on_set(): met  -> next approved target is sent
                                                                    missed -> later targets recalculated -> new offer -> athlete decides
Nothing reaches a set without an accepted offer. Everything stays inside the limits the user entered.

Modes: demo (synthetic history), bench (desk tests), real (sensor+manual). A plan uses the history of its own mode only.
The capacity regressor is used only where a trained model and enough personal history exist; otherwise a simple rule
over the athlete's own recent sets is used and labelled as such.
Not a medical or safe-training prescription."""
import json,math,time
from pathlib import Path
import db

ART=Path(__file__).resolve().parent/"artifacts"
MODES={"demo":["synthetic"],"bench":["bench"],"real":["sensor","manual"]}
# Which device results may complete a plan. A demo plan can be shown on the desk; its results stay 'bench' records.
RESULT_SOURCES={"demo":("bench",),"bench":("bench",),"real":("sensor","manual")}
EXERCISES=("pushup","squat","plank","hang")
REP=("pushup","squat")
INTENSITY=0.9                 # target = 90 % of the estimated capacity of that set
MIN_SCORE=0.5                 # helper classifier: below this score the planned rest is extended (inside the limits)
RESEND_S,MAX_ATTEMPTS=2.0,10  # device delivery: repeat until confirmed, give up after 10 tries (e.g. old firmware)
DEFAULT_LIMITS={
    "pushup":dict(min_target=5,max_target=25,max_step_pct=20,min_sets=2,max_sets=4,min_rest_s=60,max_rest_s=150),
    "squat": dict(min_target=5,max_target=30,max_step_pct=20,min_sets=2,max_sets=4,min_rest_s=60,max_rest_s=150),
    "plank": dict(min_target=15,max_target=90,max_step_pct=20,min_sets=2,max_sets=4,min_rest_s=60,max_rest_s=150),
    "hang":  dict(min_target=5,max_target=25,max_step_pct=15,min_sets=2,max_sets=4,min_rest_s=90,max_rest_s=180)}

# ---- limits ----
def check_limits(exercise,d):
    if exercise not in EXERCISES:raise ValueError("Invalid exercise")
    try:v={k:float(d[k]) for k in DEFAULT_LIMITS[exercise]}
    except (KeyError,TypeError,ValueError):raise ValueError(f"{exercise}: bütün sınırlar sayı olarak girilmeli")
    if not all(math.isfinite(x) for x in v.values()):raise ValueError("Invalid number")
    top=100 if exercise in REP else 600                       # same range as the firmware menu
    for k in ("min_sets","max_sets"):
        if v[k]!=int(v[k]):raise ValueError("Set sayısı tam sayı olmalı")
        v[k]=int(v[k])
    if exercise in REP and (v["min_target"]!=int(v["min_target"]) or v["max_target"]!=int(v["max_target"])):raise ValueError("Tekrar hedefi tam sayı olmalı")
    if not 1<=v["min_target"]<=v["max_target"]<=top:raise ValueError(f"{exercise}: hedef sınırları 1-{top} arasında ve en düşük ≤ en yüksek olmalı")
    if not 1<=v["min_sets"]<=v["max_sets"]<=8:raise ValueError("Set sınırları 1-8 arasında olmalı")
    if not 0<=v["min_rest_s"]<=v["max_rest_s"]<=600:raise ValueError("Dinlenme sınırları 0-600 sn arasında olmalı")
    if not 0<v["max_step_pct"]<=50:raise ValueError("En fazla değişim %1-50 arasında olmalı")
    return v
def get_limits(user):
    with db.connect() as c:saved={r["exercise"]:json.loads(r["limits"]) for r in c.execute("SELECT * FROM plan_limits WHERE user_id=?",(user,))}
    return {e:{**DEFAULT_LIMITS[e],**saved.get(e,{}),"saved":e in saved} for e in EXERCISES}
def save_limits(user,exercise,lim):
    lim=check_limits(exercise,lim)
    with db.connect() as c:c.execute("INSERT INTO plan_limits VALUES(?,?,?,?) ON CONFLICT(user_id,exercise) DO UPDATE SET limits=excluded.limits,updated_at=excluded.updated_at",(user,exercise,json.dumps(lim),db.now()))
    return lim

# ---- numbers ----
def _round_target(exercise,v,lim):
    v=math.floor(v+1e-9)                                      # whole repetitions / whole seconds, never rounded up
    return float(min(lim["max_target"],max(lim["min_target"],v)))
def _round_rest(v,lim):return float(min(lim["max_rest_s"],max(lim["min_rest_s"],round(v/15)*15)))
def history(user,exercise,mode):return db.user_sets(user,MODES[mode],exercise)

def capacity(user,exercise,mode,candidates,past=None):
    """Estimated capacity for each (rest, set number). basis: 'model' | 'rule' | 'none' (no history at all)."""
    past=history(user,exercise,mode) if past is None else past
    why="Masaüstü test verisiyle kişisel model kurulmaz" if mode=="bench" else ""
    if mode!="bench":
        from ai import capacity_model                         # pandas/sklearn only when a model can exist
        try:
            est,x=capacity_model.predict(past,mode,ART,exercise,candidates)
            return {"basis":"model","estimates":est,"features":x,"n_history":len(past),"note":"Random Forest Regressor"+(" · SENTETİK veriyle eğitildi" if mode=="demo" else "")}
        except capacity_model.InsufficientData as e:why=str(e)
    if past:
        last=sorted(float(r["actual"]) for r in past[-3:]);med=last[len(last)//2]
        return {"basis":"rule","estimates":[{"capacity":round(med,2)} for _ in candidates],"features":None,"n_history":len(past),
                "note":f"Kural: son {len(last)} setin ortancası. Model kullanılmadı: {why}."}
    return {"basis":"none","estimates":[None]*len(candidates),"features":None,"n_history":0,"note":"Geçmiş yok: girilen en düşük hedefle başlanır. Model kullanılmadı."}

def _score(past,exercise,mode,target,rest,set_no):
    """Success score of the existing Random Forest Classifier (helper only). None if it is not available."""
    path=ART/f"{mode}_{exercise}.joblib"
    if mode=="bench" or not past or not path.exists():return None
    import joblib,pandas as pd
    from ai import model
    last=past[-3:];a=[r["actual"] for r in last]
    x=pd.DataFrame([[target,rest,set_no,a[-1],sum(a)/len(a),sum(r["actual"]>=r["target"] for r in last)/len(last)]],columns=model.FEATURES)
    return round(model._proba(joblib.load(path)["model"],x)[0],3)

def build(user,exercise,mode,lim):
    """Sets of one exercise: [{set_no,target,rest_s,score}], plus how they were derived."""
    past=history(user,exercise,mode);recent=past[-6:]
    success=sum(r["actual"]>=r["target"] for r in recent)/len(recent) if recent else None
    lo,hi=lim["min_sets"],lim["max_sets"]
    n=lo if success is None or success<.5 else hi if success>=.8 else (lo+hi)//2
    span=lim["max_rest_s"]-lim["min_rest_s"]
    rest=_round_rest(lim["min_rest_s"]+span*(.5 if success is None else 1-success),lim)     # more misses -> longer rest
    cap=capacity(user,exercise,mode,[(rest,k) for k in range(1,n+1)],past)
    items=[];prev=None
    for k in range(1,n+1):
        e=cap["estimates"][k-1]
        t=lim["min_target"] if e is None else e["capacity"]*INTENSITY
        if past:                                              # at most max_step_pct above the last achieved result
            t=min(t,float(past[-1]["actual"])*(1+lim["max_step_pct"]/100))
        t=_round_target(exercise,t,lim)
        if prev is not None:t=min(t,prev)                     # later sets of a session are never harder than earlier ones
        prev=t;r=rest;score=_score(past,exercise,mode,t,r,k)
        while score is not None and score<MIN_SCORE and r+15<=lim["max_rest_s"]:
            r+=15;score=_score(past,exercise,mode,t,r,k)
        items.append({"exercise":exercise,"set_no":k,"set_total":n,"target":t,"rest_s":r,"score":score,"estimate":e})
    return items,{**cap,"recent_success":None if success is None else round(success,2),"items":items}

# ---- programs ----
def create_program(user,station,mode,limits,actor):
    """limits: {exercise: {...}} for the exercises to include, in order. The result waits for the athlete's approval."""
    user=db.check_user_id(user);station=int(station)
    if station not in db.STATIONS:raise ValueError("Invalid station_id")
    if mode not in MODES:raise ValueError("Invalid mode")
    if not isinstance(limits,dict) or not limits:raise ValueError("En az bir egzersiz seçin")
    limits={e:check_limits(e,l) for e,l in limits.items()}
    items=[];basis={}
    for e,l in limits.items():
        part,b=build(user,e,mode,l);items+=part;basis[e]=b
    t=db.now()
    with db.connect() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)",(user,))
        for (old,) in c.execute("SELECT id FROM programs WHERE user_id=? AND status='proposed' AND COALESCE(flow,'offer')='offer'",(user,)).fetchall():_close(c,old,"cancelled")
        pid=c.execute("INSERT INTO programs(user_id,station_id,mode,status,limits,basis,created_by,created_at,updated_at) VALUES(?,?,?,'proposed',?,?,?,?,?)",
                      (user,station,mode,json.dumps(limits),json.dumps(basis),actor,t,t)).lastrowid
        for i,it in enumerate(items,1):
            c.execute("INSERT INTO program_items(program_id,seq,exercise,set_no,set_total,target,rest_s) VALUES(?,?,?,?,?,?,?)",
                      (pid,i,it["exercise"],it["set_no"],it["set_total"],it["target"],it["rest_s"]))
        for e,l in limits.items():
            c.execute("INSERT INTO plan_limits VALUES(?,?,?,?) ON CONFLICT(user_id,exercise) DO UPDATE SET limits=excluded.limits,updated_at=excluded.updated_at",(user,e,json.dumps(l),t))
        _offer(c,pid,_next_item(c,pid),"program","pending","Yeni antrenman programı")
    return get_program(pid)

def _next_item(c,pid,exercise=None):
    q="SELECT * FROM program_items WHERE program_id=? AND status='pending'"+(" AND exercise=?" if exercise else "")+" ORDER BY seq LIMIT 1"
    return c.execute(q,(pid,exercise) if exercise else (pid,)).fetchone()
def _offer(c,pid,item,kind,status,reason,target=None,rest=None):
    p=c.execute("SELECT user_id,station_id FROM programs WHERE id=?",(pid,)).fetchone()
    return c.execute("INSERT INTO target_offers(program_id,item_id,kind,user_id,exercise,station_id,target,rest_s,reason,status,created_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
        (pid,item["id"],kind,p["user_id"],item["exercise"],p["station_id"],item["target"] if target is None else target,item["rest_s"] if rest is None else rest,reason,status,db.now())).lastrowid
def _supersede(c,pid):
    c.execute("UPDATE target_offers SET status='superseded',attempts=0,sent_at=NULL WHERE program_id=? AND status IN ('pending','accepted') AND NOT (status='accepted' AND applied_boot IS NOT NULL)",(pid,))
def _close(c,pid,status):
    c.execute("UPDATE programs SET status=?,updated_at=? WHERE id=?",(status,db.now(),pid));_supersede(c,pid)

def cancel_program(pid,user=None):
    with db.connect() as c:
        p=c.execute("SELECT * FROM programs WHERE id=?",(int(pid),)).fetchone()
        if p is None or (user is not None and p["user_id"]!=user):raise ValueError("Program bulunamadı")
        if p["status"] not in ("proposed","active"):raise ValueError("Program zaten kapalı")
        _close(c,p["id"],"cancelled")
    return get_program(pid)

def decide(offer_id,decision,user,via):
    """Athlete's answer. `user` must own the offer. Repeating the same answer is harmless; a different one is refused."""
    if decision not in ("accept","reject"):raise ValueError("Invalid decision")
    status="accepted" if decision=="accept" else "rejected";t=db.now()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")                          # web and device may answer at the same moment
        o=c.execute("SELECT * FROM target_offers WHERE id=?",(int(offer_id),)).fetchone()
        if o is None or o["user_id"]!=user:raise ValueError("Öneri bulunamadı")
        if o["status"]!="pending":
            if o["status"]==status:return dict(o)
            raise ValueError("Bu öneri artık beklemede değil")
        c.execute("UPDATE target_offers SET status=?,decided_at=?,attempts=0,sent_at=NULL WHERE id=?",(status,t,o["id"]))
        c.execute("INSERT INTO approvals(offer_id,user_id,decision,via,decided_at) VALUES(?,?,?,?,?)",(o["id"],user,decision,via,t))
        pid=o["program_id"]
        if o["kind"]=="program":
            if decision=="accept":
                for (old,) in c.execute("SELECT id FROM programs WHERE user_id=? AND status='active' AND id<>? AND COALESCE(flow,'offer')='offer'",(user,pid)).fetchall():_close(c,old,"cancelled")
            c.execute("UPDATE programs SET status=?,updated_at=? WHERE id=?",("active" if decision=="accept" else "rejected",t,pid))
        elif o["kind"]=="change":
            if decision=="accept":
                for ch in c.execute("SELECT * FROM target_changes WHERE offer_id=?",(o["id"],)).fetchall():
                    c.execute("UPDATE program_items SET target=?,rest_s=? WHERE id=? AND status='pending'",(ch["new_target"],ch["new_rest_s"],ch["item_id"]))
            else:                                             # keep the earlier approved target and pass it on
                it=_next_item(c,pid)
                if it:_offer(c,pid,it,"next","accepted","Değişiklik reddedildi, önceki hedef geçerli")
        return dict(c.execute("SELECT * FROM target_offers WHERE id=?",(o["id"],)).fetchone())

# ---- after each set ----
def on_set(row):
    """row: a stored `sets` row. Matches it with the active program of that athlete and station, then re-plans if needed.
    Returns a short note, or None if the set does not belong to a program."""
    with db.connect() as c:
        p=c.execute("SELECT * FROM programs WHERE user_id=? AND station_id=? AND status='active' AND COALESCE(flow,'offer')='offer' ORDER BY id DESC LIMIT 1",(row["user_id"],row["station_id"])).fetchone()
        if p is None or row["source"] not in RESULT_SOURCES[p["mode"]]:return None
        if c.execute("SELECT 1 FROM program_items WHERE result_set_id=?",(row["id"],)).fetchone():return None
        it=_next_item(c,p["id"],row["exercise"])
        if it is None:return None
        later=c.execute("SELECT * FROM program_items WHERE program_id=? AND exercise=? AND status='pending' AND id<>? ORDER BY seq",(p["id"],row["exercise"],it["id"])).fetchall()
    met=row["actual"]>=it["target"];changes=[];reason=""
    if not met and later:                                     # the estimate may take a moment: outside the write transaction
        changes,reason=_replan(p,it,row,later)
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        done=c.execute("UPDATE program_items SET status=?,result_set_id=?,device_target=?,actual=?,result_source=?,completed_at=? WHERE id=? AND status='pending'",
                       ("met" if met else "missed",row["id"],row["target"],row["actual"],row["source"],db.now(),it["id"])).rowcount
        if not done:return None
        _supersede(c,p["id"])                                 # an unanswered offer for the finished set is void
        nxt=_next_item(c,p["id"])
        if nxt is None:
            c.execute("UPDATE programs SET status='completed',updated_at=? WHERE id=?",(db.now(),p["id"]));return "program completed"
        if changes:
            first=changes[0];item=c.execute("SELECT * FROM program_items WHERE id=?",(first["item_id"],)).fetchone()
            oid=_offer(c,p["id"],item,"change","pending",reason,first["new_target"],first["new_rest_s"])
            for ch in changes:c.execute("INSERT INTO target_changes VALUES(?,?,?,?,?,?)",(oid,ch["item_id"],ch["old_target"],ch["new_target"],ch["old_rest_s"],ch["new_rest_s"]))
            return f"target missed, new offer {oid} waits for approval"
        _offer(c,p["id"],nxt,"next","accepted","Programda onaylanmış sonraki hedef"+("" if met else " (sınırlar daha fazla düşürmeye izin vermiyor)"))
        return "target met, next approved target queued" if met else "target missed, no change possible inside the limits"

def _replan(p,it,row,later):
    """New targets for the remaining sets of this exercise after a missed set."""
    lim=json.loads(p["limits"])[row["exercise"]];ex=row["exercise"]
    if row["source"] in MODES[p["mode"]]:                     # same data group: the new set is part of the history
        cands=[(min(lim["max_rest_s"],l["rest_s"]*1.25),l["set_no"]) for l in later]
        cap=capacity(p["user_id"],ex,p["mode"],cands)
        est=[min(float(row["actual"]),e["capacity"]) if cap["basis"]=="model" else float(row["actual"]) for e in cap["estimates"]]
        how="kapasite modeli" if cap["basis"]=="model" else "son set sonucu"
    else:                                                     # demo plan on the desk: never mix bench into synthetic history
        est=[float(row["actual"])]*len(later);how="son set sonucu"
    out=[]
    for l,e in zip(later,est):
        floor=l["target"]*(1-lim["max_step_pct"]/100)         # at most max_step_pct lower per change
        t=_round_target(ex,max(e,math.ceil(floor-1e-9)),lim)
        t=min(t,_round_target(ex,l["target"]-1,lim))          # a missed target is lowered by at least one unit
        r=max(l["rest_s"],_round_rest(l["rest_s"]*1.25,lim))
        if t!=l["target"] or r!=l["rest_s"]:out.append({"item_id":l["id"],"old_target":l["target"],"new_target":t,"old_rest_s":l["rest_s"],"new_rest_s":r})
    return out,f"Hedef {it['target']:g}, gerçekleşen {row['actual']:g}: yeniden hesaplandı ({how})"

# ---- device side of the protocol (see KOMUT_PROTOKOLU.md) ----
def device_commands(station,user,boot):
    """Commands due for this station now. Called for every live message; repeats until the ESP32 confirms."""
    if not user:return []
    t=time.time();out=[]
    with db.connect() as c:
        q="""SELECT o.*,i.set_no,i.set_total,(SELECT count(*) FROM program_items x WHERE x.program_id=o.program_id) AS n_items FROM target_offers o
            JOIN programs p ON p.id=o.program_id JOIN program_items i ON i.id=o.item_id
            WHERE o.station_id=? AND o.user_id=? AND i.status='pending' AND o.status=? AND p.status IN ('proposed','active')
            AND COALESCE(p.flow,'offer')='offer' ORDER BY o.id DESC LIMIT 1"""
        old=c.execute("SELECT * FROM target_offers WHERE station_id=? AND user_id=? AND status IN ('rejected','superseded') AND shown_boot=? AND cancelled=0 ORDER BY id LIMIT 2",(station,user,boot)).fetchall()
        todo=[(x,f"OFFERCANCEL {x['id']} {station}") for x in old]
        for status in ("accepted","pending"):                 # a running program and a new proposal can exist together
            o=c.execute(q,(station,user,status)).fetchone()
            if o is None:continue
            tail=f"{o['id']} {station} {user} {o['exercise']} {o['target']:g} {o['rest_s']:g}"
            if status=="accepted" and o["applied_boot"]!=boot:todo.append((o,f"APPLY {tail}"))
            elif status=="pending" and o["shown_boot"]!=boot:
                n=o["n_items"] if o["kind"]=="program" else o["set_total"]
                todo.append((o,f"OFFER {tail} {o['set_no']} {n} {'P' if o['kind']=='program' else 'C'}"))
        for x,line in todo:
            if x["attempts"]>=MAX_ATTEMPTS or (x["sent_at"] and t-x["sent_at"]<RESEND_S):continue
            c.execute("UPDATE target_offers SET sent_at=?,attempts=attempts+1 WHERE id=?",(t,x["id"]));out.append(line)
    return out

def device_message(d,boot):
    """offer_ack | offer_reply | target_applied | offer_cancelled from the ESP32. Returns a note for the log.
    offer, station, user and exercise must all match the stored offer, otherwise the message is refused."""
    kind=d["type"];oid=int(d["offer_id"]);ok=d.get("ok") is True;msg=str(d.get("msg") or "")[:60]
    with db.connect() as c:o=c.execute("SELECT * FROM target_offers WHERE id=?",(oid,)).fetchone()
    if o is None:raise ValueError("Unknown offer")
    if int(d["station_id"])!=o["station_id"]:raise ValueError("Offer belongs to another station")
    if kind!="offer_cancelled" and (d.get("user_id")!=o["user_id"] or d.get("exercise")!=o["exercise"]):raise ValueError("Offer belongs to another athlete/exercise")
    def put(sql,*a):
        with db.connect() as c:c.execute("UPDATE target_offers SET "+sql+" WHERE id=?",(*a,oid))
    if kind=="offer_ack":
        if ok:put("shown_boot=?,attempts=0,sent_at=NULL,device_msg=?",boot,"shown")
        else:put("device_msg=?","refused: "+msg)
        return f"offer {oid} "+("shown on device" if ok else "refused by device: "+msg)
    if kind=="offer_reply":
        # The device still shows this offer: confirm again (APPLY / OFFERCANCEL) even if it was decided elsewhere meanwhile.
        put("shown_boot=?,cancelled=0,attempts=0,sent_at=NULL",boot)
        r=decide(oid,d.get("decision"),o["user_id"],"device");return f"offer {oid} {r['status']} on device"
    if kind=="target_applied":
        if o["status"]!="accepted":raise ValueError("Target was not approved")
        if ok:
            if abs(float(d["target"])-o["target"])>.05 or abs(float(d["rest_s"])-o["rest_s"])>.5:raise ValueError("Device applied different values")
            put("applied_boot=?,shown_boot=COALESCE(shown_boot,?),attempts=0,sent_at=NULL,device_msg='applied'",boot,boot)
            return f"offer {oid} applied for the next set"
        if msg=="queued":put("attempts=0,device_msg='queued'")   # a set is running: applied when it ends
        else:put("device_msg=?","refused: "+msg)
        return f"offer {oid} not applied yet: {msg}"
    put("cancelled=1,attempts=0,sent_at=NULL");return f"offer {oid} cancelled on device"

def station_user_changed(station,user):
    """A card/user was (re)assigned at a station: targets on the device may belong to someone else, so send ours again."""
    with db.connect() as c:
        c.execute("""UPDATE target_offers SET shown_boot=CASE status WHEN 'pending' THEN NULL ELSE shown_boot END,applied_boot=NULL,attempts=0,sent_at=NULL
            WHERE station_id=? AND user_id=? AND status IN ('pending','accepted') AND item_id IN (SELECT i.id FROM program_items i JOIN programs p ON p.id=i.program_id
            WHERE i.status='pending' AND p.status IN ('proposed','active'))""",(station,user))

def resend(program_id,user=None):
    """Try the device again after MAX_ATTEMPTS (e.g. the teammate's firmware was uploaded in the meantime)."""
    p=get_program(program_id)
    if user is not None and p["user_id"]!=user:raise ValueError("Program bulunamadı")
    with db.connect() as c:c.execute("UPDATE target_offers SET attempts=0,sent_at=NULL,device_msg=NULL WHERE program_id=?",(p["id"],))
    return get_program(program_id)

# ---- reading ----
def get_program(pid):
    with db.connect() as c:
        p=c.execute("SELECT p.*,u.name FROM programs p LEFT JOIN users u ON u.user_id=p.user_id WHERE p.id=?",(int(pid),)).fetchone()
        if p is None:raise ValueError("Program bulunamadı")
        p=dict(p);p["limits"]=json.loads(p["limits"]);p["basis"]=json.loads(p["basis"])
        if p.get("flow")=="coach":p["prescription"]=prescription(p["id"])
        p["items"]=[dict(r) for r in c.execute("SELECT * FROM program_items WHERE program_id=? ORDER BY seq",(p["id"],))]
        p["offers"]=[dict(r) for r in c.execute("SELECT o.*,a.via FROM target_offers o LEFT JOIN approvals a ON a.offer_id=o.id WHERE o.program_id=? ORDER BY o.id",(p["id"],))]
        for o in p["offers"]:
            o["delivery"]=("applied" if o["applied_boot"] else "failed" if o["attempts"]>=MAX_ATTEMPTS or str(o["device_msg"] or "").startswith("refused")
                           else "queued" if o["device_msg"]=="queued" else "shown" if o["shown_boot"] else "waiting")
            o["changes"]=[dict(r) for r in c.execute("SELECT t.*,i.set_no FROM target_changes t JOIN program_items i ON i.id=t.item_id WHERE offer_id=? ORDER BY i.seq",(o["id"],))]
            for k in ("sent_at","shown_boot","applied_boot","attempts","cancelled"):o.pop(k)
        return p
def programs(user=None,limit=20):
    with db.connect() as c:
        ids=[r[0] for r in c.execute("SELECT id FROM programs WHERE COALESCE(flow,'offer')='offer'"+(" AND user_id=?" if user else "")+" ORDER BY status IN ('proposed','active') DESC,id DESC LIMIT ?",(user,limit) if user else (limit,))]
    return [get_program(i) for i in ids]


# =====================================================================================================================
# COACH FLOW: AI proposal after each workout session -> coach review/edit -> approval -> PROG command to the ESP32
# =====================================================================================================================
SAMPLE_SOURCES=("synthetic",)                  # sample history of the local demo (never mixed with device records)
DEVICE_SOURCES=("bench","sensor","manual")
COACH_DEFAULTS={"pushup":dict(sets=3,target=10,rest_s=60),"squat":dict(sets=3,target=12,rest_s=60),
                "plank":dict(sets=3,target=30,rest_s=60),"hang":dict(sets=3,target=10,rest_s=90)}
EXN={"pushup":"Şınav","squat":"Squat","plank":"Plank","hang":"Hangboard"}
BIG_GAIN=1.15                 # mean result >= 115 % of the target -> larger step
LOW_CONSISTENCY=60            # rep consistency (0-100) below this -> no increase
MANY_BREAKS=2                 # mean hold breaks per set at/above this -> no increase
PROG_RESEND_S=2.0
_prog_sent={}                 # (station,user,program) -> last send time (in-memory resend timer)

STEP={"pushup":1,"squat":1,"plank":5,"hang":2}   # one progression step: repetitions / seconds
def _unit(ex):return STEP[ex]
def _unit_name(ex):return "tekrar" if ex in REP else "sn"
def _floor_unit(ex,v):
    if ex=="plank":return float(max(5,5*math.floor((v+1e-9)/5)))   # plank holds in steps of 5 s
    return float(math.floor(v+1e-9))                               # whole repetitions / whole seconds
def _clamp(v,lo,hi):return max(lo,min(hi,v))
def _fmt(v):return f"{v:g}"

def _coach_program(user,status,limit=1):
    with db.connect() as c:
        return [r[0] for r in c.execute("SELECT id FROM programs WHERE user_id=? AND status=? AND flow='coach' ORDER BY id DESC LIMIT ?",(user,status,limit))]
def prescription(pid):
    """{exercise: {sets, target, rest_s}} of one program (one row per set in program_items, same values per exercise)."""
    out={}
    with db.connect() as c:
        for r in c.execute("SELECT exercise,set_total,target,rest_s FROM program_items WHERE program_id=? ORDER BY seq",(int(pid),)):
            out.setdefault(r["exercise"],{"sets":int(r["set_total"]),"target":float(r["target"]),"rest_s":float(r["rest_s"])})
    return out
def active_coach_program(user):
    ids=_coach_program(user,"active");return ids[0] if ids else None

def latest_session(user,sources=DEVICE_SOURCES):
    """session_id of the athlete's most recent session in one source group (None if there is none)."""
    ss=list(sources)
    with db.connect() as c:
        r=c.execute("SELECT session_id FROM sets WHERE user_id=? AND source IN ("+",".join("?" for _ in ss)+") ORDER BY recorded_at DESC,id DESC LIMIT 1",[user,*ss]).fetchone()
    return r[0] if r else None

def _mean(v):
    v=[float(x) for x in v if isinstance(x,(int,float)) and not isinstance(x,bool)]
    return sum(v)/len(v) if v else None

def _model_estimate(user,ex,group,rest):
    """Random Forest capacity estimate, only where a trained model may answer. Returns (value or None, note)."""
    mode="demo" if group=="ornek" else None
    if group=="cihaz":
        # real athlete data (sensor/manual) can use the real-data model if one was ever trained; desk tests never
        with db.connect() as c:
            n=c.execute("SELECT count(*) FROM sets WHERE user_id=? AND exercise=? AND source IN ('sensor','manual')",(user,ex)).fetchone()[0]
        mode="real" if n else None
    if mode is None:return None,"Kural tabanlı (gerçek veri modeli için yeterli veri yok)"
    c=capacity(user,ex,mode,[(rest,1)])
    if c["basis"]!="model":return None,"Kural tabanlı ("+("örnek geçmiş" if mode=="demo" else "gerçek veri")+" için model kullanılamadı)"
    note="Random Forest tahmini, örnek verilerle eğitilmiş model (gerçek sporcu modeli değildir)" if mode=="demo" else "Random Forest tahmini (gerçek veri modeli)"
    return c["estimates"][0]["capacity"],note

def next_exercise(ex,prev,sets,lim,estimate=None):
    """Next prescription for one exercise from the sets of the last session.
    prev: {sets,target,rest_s} currently assigned (None: take the targets used in those sets).
    sets: rows of that session for this exercise (target, actual, rest_before_s, metrics). Pure function.
    Returns ({sets,target,rest_s}, reason, evidence)."""
    u=_unit(ex);un=_unit_name(ex);pct=lim["max_step_pct"]/100
    lo_t,hi_t=float(lim["min_target"]),float(lim["max_target"]);lo_s,hi_s=int(lim["min_sets"]),int(lim["max_sets"])
    lo_r,hi_r=float(lim["min_rest_s"]),float(lim["max_rest_s"])
    if not sets:
        base=prev or COACH_DEFAULTS[ex]
        keep={"sets":int(_clamp(base["sets"],lo_s,hi_s)),"target":float(_clamp(base["target"],lo_t,hi_t)),"rest_s":float(_clamp(base["rest_s"],lo_r,hi_r))}
        return keep,"Son antrenmanda yapılmadı: önceki hedef korunuyor.",{"sets_done":0}
    used=_mean([r["target"] for r in sets]);acts=[float(r["actual"]) for r in sets]
    n=len(sets);met=sum(a>=float(r["target"]) for a,r in zip(acts,sets));mean=sum(acts)/n;best=max(acts)
    rests=[float(r["rest_before_s"]) for r in sets[1:]] or [float(sets[0]["rest_before_s"])]
    cur=prev or {"sets":n,"target":used,"rest_s":float(round(sum(rests)/len(rests)/15)*15)}
    tgt=float(cur["target"]);nsets=int(cur["sets"]);rest=float(cur["rest_s"])
    ms=[r["metrics"] if isinstance(r.get("metrics"),dict) else (json.loads(r["metrics"]) if r.get("metrics") else {}) for r in sets]
    cons=_mean(m.get("consistency") for m in ms) if ex in REP else None
    tempo=_mean(m.get("rep_time_mean_s") for m in ms) if ex in REP else None
    breaks=_mean(m.get("hold_breaks") for m in ms) if ex not in REP else None
    ratio=mean/used if used else 1.0
    ev={"sets_done":n,"sets_met":met,"mean":round(mean,1),"best":best,"target_used":used,"consistency":None if cons is None else round(cons),
        "rep_time_s":None if tempo is None else round(tempo,2),"hold_breaks":None if breaks is None else round(breaks,1),"estimate":estimate}
    head=f"Son antrenman: {met}/{n} sette hedef ({_fmt(used)} {un}) tuttu, ortalama {mean:.1f} {un}"
    new_t,new_s,new_r=tgt,nsets,rest;why=[]
    if met==n:
        if cons is not None and cons<LOW_CONSISTENCY:why.append(f"hareket tutarlılığı düşük (%{cons:.0f}): hedef aynı kalıyor")
        elif breaks is not None and breaks>=MANY_BREAKS:why.append(f"pozisyonda sık kopma var (set başına {breaks:.1f}): hedef aynı kalıyor")
        else:
            cand=used+(2*u if ratio>=BIG_GAIN else u)
            if ratio>=BIG_GAIN:cand=min(cand,max(used+u,_floor_unit(ex,mean)))   # never above the average actually reached
            cand=min(cand,max(used+u,_floor_unit(ex,used*(1+pct))))             # at most max_step_pct per change
            capped=False
            if estimate is not None:
                cap=max(used,_floor_unit(ex,estimate))
                if cap<cand:cand=cap;capped=True
            cand=_clamp(cand,lo_t,hi_t)
            if cand>tgt:
                new_t=cand;why.insert(0,f"hedef {_fmt(tgt)} → {_fmt(new_t)} {un}")
                if capped:why.append(f"artış model tahminiyle (~{estimate:.0f} {un}) sınırlandı")
            elif used>=hi_t and nsets<hi_s:new_s=nsets+1;why.insert(0,f"hedef üst sınırda: set sayısı {nsets} → {new_s}")
            elif capped:why.insert(0,f"hedef korunuyor: model tahmini (~{estimate:.0f} {un}) daha fazla artışı desteklemiyor")
            else:why.insert(0,"hedef korunuyor (sınırlar daha fazla artışa izin vermiyor)")
            if ratio>=BIG_GAIN and rest-15>=lo_r:new_r=rest-15;why.append(f"dinlenme {_fmt(rest)} → {_fmt(new_r)} sn")
    elif met*2>=n:
        why.append("hedef korunuyor")
        if acts[-1]<float(sets[-1]["target"]) and rest+15<=hi_r:new_r=rest+15;why.append(f"son set zorlandı: dinlenme {_fmt(rest)} → {_fmt(new_r)} sn")
    else:
        cand=max(_floor_unit(ex,mean),_floor_unit(ex,math.ceil(used*(1-pct)-1e-9)))
        cand=_clamp(min(cand,used-u),lo_t,hi_t)
        if cand<tgt:new_t=cand;why.append(f"hedefe ulaşılamadı: hedef {_fmt(tgt)} → {_fmt(new_t)} {un}")
        else:why.append("hedefe ulaşılamadı; hedef zaten alt sınırda")
        if rest+15<=hi_r:new_r=rest+15;why.append(f"dinlenme {_fmt(rest)} → {_fmt(new_r)} sn")
    out={"sets":int(_clamp(new_s,lo_s,hi_s)),"target":float(_clamp(new_t,lo_t,hi_t)),"rest_s":float(_clamp(new_r,lo_r,hi_r))}
    return out,head+"; "+", ".join(why)+".",ev

def propose_next(user,session_id=None,actor="ai",sources=DEVICE_SOURCES):
    """AI proposal for the athlete's next workout, from one finished session (default: the latest device session).
    Waits for the coach (status 'proposed'). Returns the program, or None if there is no session to learn from."""
    user=db.check_user_id(user)
    if session_id is None:session_id=latest_session(user,sources)
    if session_id is None:return None
    rows=db.session_sets(user,session_id,sources)
    if not rows:return None
    group="ornek" if set(r["source"] for r in rows)<=set(SAMPLE_SOURCES) else "cihaz"
    if group=="cihaz" and any(r["source"] in SAMPLE_SOURCES for r in rows):raise ValueError("Sample and device records never mix")
    act=active_coach_program(user);prev=prescription(act) if act else {}
    lim=get_limits(user);plan={};basis={}
    for ex in EXERCISES:
        sets=[r for r in rows if r["exercise"]==ex]
        rest=float((prev.get(ex) or COACH_DEFAULTS[ex])["rest_s"])
        est,method=_model_estimate(user,ex,group,rest) if sets else (None,"—")
        out,reason,ev=next_exercise(ex,prev.get(ex),sets,lim[ex],est)
        plan[ex]=out;basis[ex]={"reason":reason,"before":prev.get(ex),"after":out,"evidence":ev,"method":method}
    changed=[ex for ex in EXERCISES if basis[ex]["before"] and (plan[ex]["target"],plan[ex]["sets"],plan[ex]["rest_s"])!=(basis[ex]["before"]["target"],basis[ex]["before"]["sets"],basis[ex]["before"]["rest_s"])]
    up=[EXN[e] for e in changed if plan[e]["target"]>basis[e]["before"]["target"] or plan[e]["sets"]>basis[e]["before"]["sets"]]
    down=[EXN[e] for e in changed if plan[e]["target"]<basis[e]["before"]["target"]]
    if not prev:summary="Başlangıç programı: "+("örnek geçmişin" if group=="ornek" else "son antrenmanın")+" sonuçlarına göre hazırlandı."
    else:
        parts=[]
        if up:parts.append(", ".join(up)+" için yük artırıldı")
        if down:parts.append(", ".join(down)+" için hedef düşürüldü")
        rest_only=[EXN[e] for e in changed if EXN[e] not in up+down]
        if rest_only:parts.append(", ".join(rest_only)+" için dinlenme ayarlandı")
        summary=("; ".join(parts) if parts else "Hedefler korunuyor")+"."
    mode="demo" if group=="ornek" else ("real" if any(r["source"] in ("sensor","manual") for r in rows) else "bench")
    station=next((r["station_id"] for r in rows if r.get("station_id")),1)
    t=db.now()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        c.execute("UPDATE programs SET status='cancelled',updated_at=? WHERE user_id=? AND status='proposed' AND flow='coach'",(t,user))
        pid=c.execute("""INSERT INTO programs(user_id,station_id,mode,status,limits,basis,created_by,created_at,updated_at,flow,source_session,summary)
                         VALUES(?,?,?,'proposed',?,?,?,?,?,'coach',?,?)""",
                      (user,station,mode,json.dumps({e:lim[e] for e in EXERCISES}),json.dumps({"group":group,"exercises":basis}),actor,t,t,session_id,summary)).lastrowid
        _write_items(c,pid,plan)
    return get_program(pid)

def _write_items(c,pid,plan):
    c.execute("DELETE FROM program_items WHERE program_id=?",(pid,))
    seq=0
    for ex in EXERCISES:
        if ex not in plan:continue
        n=plan[ex]["sets"]
        for k in range(1,n+1):
            seq+=1;c.execute("INSERT INTO program_items(program_id,seq,exercise,set_no,set_total,target,rest_s) VALUES(?,?,?,?,?,?,?)",
                             (pid,seq,ex,k,n,plan[ex]["target"],plan[ex]["rest_s"]))

def check_prescription(plan):
    """Coach edits: {exercise: {sets, target, rest_s}}. Same ranges as the device accepts."""
    if not isinstance(plan,dict) or not plan:raise ValueError("Program boş olamaz")
    out={}
    for ex,v in plan.items():
        if ex not in EXERCISES or not isinstance(v,dict):raise ValueError("Geçersiz egzersiz")
        try:n=float(v["sets"]);t=float(v["target"]);r=float(v["rest_s"])
        except (KeyError,TypeError,ValueError):raise ValueError(f"{EXN[ex]}: set, hedef ve dinlenme sayı olmalı")
        if not all(math.isfinite(x) for x in (n,t,r)):raise ValueError("Geçersiz sayı")
        if n!=int(n) or not 1<=n<=8:raise ValueError(f"{EXN[ex]}: set sayısı 1-8 arasında tam sayı olmalı")
        top=100 if ex in REP else 600
        if (ex in REP and t!=int(t)) or not 1<=t<=top:raise ValueError(f"{EXN[ex]}: hedef 1-{top} arasında"+(" tam sayı" if ex in REP else "")+" olmalı")
        if not 0<=r<=600:raise ValueError(f"{EXN[ex]}: dinlenme 0-600 sn arasında olmalı")
        out[ex]={"sets":int(n),"target":t,"rest_s":r}
    return out

def approve(pid,plan,actor):
    """The coach approves a proposal (optionally edited). The previous active program becomes 'completed'.
    The device receives the new program with PROG at the athlete's next RFID login (or right away if logged in)."""
    plan=check_prescription(plan);t=db.now()
    with db.connect() as c:
        c.execute("BEGIN IMMEDIATE")
        p=c.execute("SELECT * FROM programs WHERE id=?",(int(pid),)).fetchone()
        if p is None or p["flow"]!="coach":raise ValueError("Program bulunamadı")
        if p["status"]!="proposed":raise ValueError("Bu öneri artık inceleme beklemiyor")
        missing=[e for e in EXERCISES if e not in plan]
        if missing:
            old=prescription(p["id"])
            for e in missing:
                if e in old:plan[e]=old[e]
        c.execute("UPDATE programs SET status='completed',updated_at=? WHERE user_id=? AND status='active' AND flow='coach'",(t,p["user_id"]))
        _write_items(c,p["id"],plan)
        b=json.loads(p["basis"]);edited=[]
        for e,v in plan.items():
            ai=(b.get("exercises",{}).get(e) or {}).get("after")
            if ai and (ai["sets"],ai["target"],ai["rest_s"])!=(v["sets"],v["target"],v["rest_s"]):edited.append(e)
        b["coach_edited"]=edited
        c.execute("UPDATE programs SET status='active',approved_by=?,approved_at=?,updated_at=?,basis=?,delivered_at=NULL,delivered_station=NULL WHERE id=?",
                  (actor,t,t,json.dumps(b),p["id"]))
    return get_program(pid)

def reject(pid):
    with db.connect() as c:
        p=c.execute("SELECT * FROM programs WHERE id=?",(int(pid),)).fetchone()
        if p is None or p["flow"]!="coach":raise ValueError("Program bulunamadı")
        if p["status"]!="proposed":raise ValueError("Bu öneri artık inceleme beklemiyor")
        c.execute("UPDATE programs SET status='rejected',updated_at=? WHERE id=?",(db.now(),p["id"]))
    return get_program(pid)

def prog_command(station,user,pid):
    pr=prescription(pid)
    return f"PROG {station} {user} {pid} "+" ".join(f"{e}:{pr[e]['sets']}:{_fmt(pr[e]['target'])}:{_fmt(pr[e]['rest_s'])}" for e in EXERCISES if e in pr)

def device_program_command(station,user,device_prog):
    """Called for every live message of a station. device_prog = program id the ESP32 currently holds for that athlete
    (0 = none). Sends the athlete's approved program until the device reports it, then marks it delivered."""
    if not user:return []
    pid=active_coach_program(user)
    if pid is None:return []
    if device_prog==pid:
        with db.connect() as c:
            c.execute("UPDATE programs SET delivered_at=?,delivered_station=? WHERE id=? AND delivered_at IS NULL",(db.now(),station,pid))
        return []
    key=(station,user,pid);t=time.time()
    if t-_prog_sent.get(key,0)<PROG_RESEND_S:return []
    _prog_sent[key]=t
    return [prog_command(station,user,pid)]

def after_session(user,session_id,station,source):
    """Logout event: close the session and, if it has recorded sets, prepare the next AI proposal for the coach."""
    if not db.end_session(user,session_id,station,source):return "session already closed"
    if not db.session_sets(user,session_id):return "session closed (no recorded sets, no new proposal)"
    p=propose_next(user,session_id,"ai")
    return f"session closed, AI proposal {p['id']} waits for the coach" if p else "session closed"

def coach_view(user,include_proposal=True,history=5):
    """What the program pages show: active (sent) program, the pending AI proposal (coach only), approved history."""
    user=db.check_user_id(user)
    act=active_coach_program(user);prop=_coach_program(user,"proposed")
    with db.connect() as c:
        past=[r[0] for r in c.execute("SELECT id FROM programs WHERE user_id=? AND flow='coach' AND approved_at IS NOT NULL AND id<>? ORDER BY approved_at DESC LIMIT ?",(user,act or 0,history))]
    return {"user":user,"name":db.user_name(user),"active":get_program(act) if act else None,
            "proposal":get_program(prop[0]) if include_proposal and prop else None,"history":[get_program(i) for i in past]}
