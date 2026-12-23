"""Local coach dashboard server (two stations). Standard library HTTP server, no framework.

python app.py --demo                       # local only: http://127.0.0.1:8000 (first start: demo accounts + sample history)
CLIMBTRACK_TOKEN=... python app.py --lan   # also other devices on the same Wi-Fi (read-only, token login)

Security model (class prototype on a trusted hotspot, plain HTTP, not encrypted):
- The PC itself (127.0.0.1) has full access: register cards, train models, label sets.
- Other LAN devices need the token once (/login?token=...), get an HttpOnly cookie and can only VIEW (GET).
- The ESP32 posts to /api/ingest with the X-ClimbTrack-Token header (same token).
- Accounts: coach and athlete sessions (HttpOnly cookie). An athlete only ever gets their own data; coach-only
  endpoints answer 403. The local demo password (123) is accepted only from this PC, never from other devices.
"""
import argparse,base64,datetime,hashlib,hmac,json,os,re,secrets,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import athletes,db,demo_seed,ingest,planner
import pandas as pd
from ai import capacity_model,model,motion_model
ROOT=Path(__file__).resolve().parent
ART=ROOT/"artifacts"
STATIC=ROOT/"static"
TOKEN=os.environ.get("CLIMBTRACK_TOKEN","")
INGEST_SOURCE="bench"     # Wi-Fi records default to desk-test source; real data needs an explicit choice
COOKIE="ct_auth"
SESSION_COOKIE="ct_session"
COOKIE_SECRET=secrets.token_hex(16)   # cookie value is derived from the token with a per-run secret
MODES=("demo","real")
BLYNK=None                # optional Blynk Cloud bridge (blynk_bridge.py); None = off (default)

def cookie_value():
    return hmac.new(COOKIE_SECRET.encode(),TOKEN.encode(),hashlib.sha256).hexdigest() if TOKEN else ""
def make_session_cookie(u):
    payload={"u":u["user_id"],"r":u.get("role") or "athlete","n":u.get("name") or u["user_id"],"exp":int(time.time())+43200}
    raw=base64.urlsafe_b64encode(json.dumps(payload,separators=(",",":")).encode("utf-8")).decode("ascii").rstrip("=")
    sig=hmac.new(COOKIE_SECRET.encode(),raw.encode("ascii"),hashlib.sha256).hexdigest()
    return f"{raw}.{sig}"
def parse_session_cookie(cookie_header):
    for part in (cookie_header or "").split(";"):
        k,_,v=part.strip().partition("=")
        if k!=SESSION_COOKIE or "." not in v:continue
        raw,_,sig=v.partition(".")
        want=hmac.new(COOKIE_SECRET.encode(),raw.encode("ascii"),hashlib.sha256).hexdigest()
        if not hmac.compare_digest(sig,want):return None
        try:
            pad="="*((4-len(raw)%4)%4)
            data=json.loads(base64.urlsafe_b64decode(raw+pad).decode("utf-8"))
        except (ValueError,TypeError):return None
        if not isinstance(data,dict) or data.get("exp",0)<time.time():return None
        if data.get("r") not in ("coach","athlete") or not data.get("u"):return None
        return data
    return None
def dataframe(mode):
    return pd.DataFrame(db.rows("synthetic" if mode=="demo" else ["sensor","manual"]),columns=db.COLS)
def train(mode):
    df=dataframe(mode)
    # The demo classifier keeps its own data set (demo.csv, D..). demo_plan.csv (P..) belongs to the capacity regressor.
    if mode=="demo":df=df[df.user_id.str.startswith("D")]
    return model.fit(df,mode,ART)
def train_capacity(mode):
    if mode not in MODES:raise ValueError("Invalid mode")
    return capacity_model.fit(capacity_model.load_rows(mode),mode,ART)
def capacity_metrics(mode):
    if mode not in MODES:raise ValueError("Invalid mode")
    path=ART/f"capacity_{mode}_metrics.json"
    return {**(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"mode":mode,"models":{}}),"labels":capacity_model.LABELS}
def capacity_now(user,mode):
    if mode not in planner.MODES:raise ValueError("Invalid mode")
    out={}
    for e,l in planner.get_limits(user).items():
        c=planner.capacity(user,e,mode,[((l["min_rest_s"]+l["max_rest_s"])/2,1)])
        out[e]={"basis":c["basis"],"note":c["note"],"n_history":c["n_history"],"estimate":c["estimates"][0]}
    return {"mode":mode,"exercises":out}
def model_file(mode,ex):
    """Path of a TRAINED model. Untrained models never produce a result (no fallback, no default score)."""
    path=model.model_path(ART,mode,ex)
    if not path.exists():
        raise ValueError(f"Model not trained: {'synthetic demo' if mode=='demo' else 'real-data'} model for {ex} does not exist "
                         f"(train it first; real data needs enough recorded sets). No result is produced.")
    return path
def _ex(ex):
    if ex not in model.EXERCISES:raise ValueError("Invalid exercise")
    return ex
def predict(data):
    mode=data["mode"];ex=_ex(data["exercise"])
    if mode not in MODES:raise ValueError("Invalid mode")
    return model.predict(dataframe(mode),model_file(mode,ex),data["user"],ex,float(data["target"]),float(data["rest"]),int(data["set_index"]))
def recommend(data):
    mode=data["mode"];ex=_ex(data["exercise"])
    if mode not in MODES:raise ValueError("Invalid mode")
    user=db.check_user_id(data["user"])
    lim={k:float(data[k]) for k in ("min_target","max_target","max_step_pct","min_score")}
    if data.get("save"):db.save_limits(user,ex,**lim)
    return model.recommend(dataframe(mode),model_file(mode,ex),user,ex,float(data["rest"]),int(data["set_index"]),**lim)
SOURCE_GROUPS={"bench":"bench","synthetic":"synthetic","sensor":"sensor","manual":"manual","real":["sensor","manual"]}
def _summary(rs):
    if not rs:return {"sets":0}
    return {"sets":len(rs),"sessions":len({r["session_id"] for r in rs}),
            "success_rate":round(sum(r["actual"]>=r["target"] for r in rs)/len(rs),3),
            "mean_actual":round(sum(r["actual"] for r in rs)/len(rs),2),
            "best_actual":max(r["actual"] for r in rs)}
def history(user,exercise,source):
    """Per-set history plus a short user summary. Source groups are never mixed."""
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",user or ""):raise ValueError("Invalid user ID")
    _ex(exercise)
    if source not in SOURCE_GROUPS:raise ValueError("Invalid source")
    all_sets=db.user_sets(user,SOURCE_GROUPS[source])
    sets=[r for r in all_sets if r["exercise"]==exercise]
    return {"user":user,"name":db.user_name(user),"exercise":exercise,"source":source,
            "first_recorded":all_sets[0]["recorded_at"] if all_sets else None,
            "last_recorded":all_sets[-1]["recorded_at"] if all_sets else None,
            "summary":{"all":_summary(all_sets),**{e:_summary([r for r in all_sets if r["exercise"]==e]) for e in model.EXERCISES}},
            "sets":[{**{k:r[k] for k in ("session_id","set_index","target","actual","rest_before_s","rest_measured","recorded_at","station_id")},
                     "metrics":json.loads(r["metrics"]) if r.get("metrics") else None} for r in sets]}
def compare(users,exercise,source):
    """Side-by-side history of several users (coach comparison). Same source group for all."""
    if source not in SOURCE_GROUPS:raise ValueError("Invalid source")
    _ex(exercise)
    if not 1<=len(users)<=4:raise ValueError("Choose 1-4 users")
    out=[]
    for u in users:
        db.check_user_id(u)
        rs=db.user_sets(u,SOURCE_GROUPS[source],exercise)
        ms=[json.loads(r["metrics"]) for r in rs if r.get("metrics")]
        cons=[m["consistency"] for m in ms if isinstance(m.get("consistency"),(int,float))]
        out.append({"user":u,"name":db.user_name(u),"summary":_summary(rs),
                    "mean_consistency":round(sum(cons)/len(cons),1) if cons else None,
                    "series":[{"i":i+1,"target":r["target"],"actual":r["actual"],"recorded_at":r["recorded_at"]} for i,r in enumerate(rs)]})
    return {"exercise":exercise,"source":source,"users":out}
def replay(set_id):
    r=db.set_row(int(set_id))
    if r is None:raise ValueError("Unknown set")
    rows=db.set_samples(r)
    if not rows:raise ValueError("No samples recorded for this set")
    t0=rows[0]["device_ms"];boot=rows[0]["boot"]
    samples=[[round((x["device_ms"]-t0)/1000,3),x["distance"]] for x in rows if x["boot"]==boot]
    m=json.loads(r["metrics"]) if r.get("metrics") else {}
    return {"set":{k:r[k] for k in ("id","user_id","session_id","set_index","exercise","target","actual","rest_before_s","station_id","source","recorded_at","label")},
            "metrics":m,"cal":m.get("cal"),"samples":samples}
def model_status(mode):
    path=ART/f"{mode}_metrics.json"
    rep=json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    return {ex:{"trained":model.model_path(ART,mode,ex).exists(),"status":rep.get("models",{}).get(ex,{}).get("status","not trained")}
            for ex in ("pushup","squat","plank","hang")}
def dataset():
    """Model Lab: what data exists, kept per source; whether real data is enough to train."""
    real=dataframe("real")
    return {"sources":db.dataset_summary(),"real_readiness":model.readiness(real),"real_sets":int(len(real)),
            "models":{m:model_status(m) for m in MODES},
            "rules":{"min_rows":model.MIN_ROWS,"min_users":model.MIN_USERS,"test_size":model.TEST_SIZE},
            "groups":{"demo":["synthetic"],"real":["sensor","manual"],"not_for_training":["bench"]},
            "motion_labels":{s:motion_model.label_counts(s) for s in ("bench","sensor")}}
def coach(mode,user,exercise):
    """AI Coach: plain statistics of the athlete's history (always) + whether a trained model may answer."""
    if mode not in MODES:raise ValueError("Invalid mode")
    _ex(exercise);user=db.check_user_id(user)
    df=model.validate(dataframe(mode))          # chronological order (oldest first), same as the model uses
    g=df[(df.user_id==user)&(df.exercise==exercise)]
    rec=[{"target":float(r.target),"actual":float(r.actual),"rest":float(r.rest_before_s),"recorded_at":r.recorded_at.isoformat()}
         for r in g.tail(12).itertuples()]
    return {"mode":mode,"user":user,"name":db.user_name(user),"exercise":exercise,
            "analysis":model.analyze(df,user,exercise) if len(g) else None,"recent":rec,
            "model":model_status(mode)[exercise],"readiness":(ready:=model.readiness(df)[exercise]),
            "data_note":"synthetic" if mode=="demo" else ("real" if ready["ready"] else "insufficient")}
def _sanitize_station(r,ath_id):
    if r.get("user_id")==ath_id:return r
    busy=bool(r.get("user_id"))
    return {**r,"user_id":None,"name":None,"user_name":None,"rfid_uid":None,
            "reps":0,"half_reps":0,"distance":None,"elapsed":None,"session_id":None,"set_no":None,"set_total":None,"prog_id":None,
            "hang":None,"hold_longest":0,"in_position":0,"armed":0,
            "state":"IDLE","status":"IDLE" if r.get("connected") else r.get("status"),
            "rate_hz":0.0,"busy_other":busy}
def live_payload(after,ath_id=None):
    st={r["station_id"]:r for r in db.all_live()}
    now=time.time();stations=[];rates=db.sample_rates()
    allowed=set()
    for i in db.STATIONS:
        r=st.get(i,{"station_id":i})
        age=None
        if r.get("updated_at"):
            try:age=round(now-datetime.datetime.fromisoformat(r["updated_at"]).timestamp(),2)
            except ValueError:age=None
        r["age_s"]=age
        r["connected"]=age is not None and age<2.5 and r.get("status")!="DISCONNECTED"
        r["rate_hz"]=rates.get(i,0.0)
        if ath_id is not None:
            if r.get("user_id")==ath_id:allowed.add(i)
            else:r=_sanitize_station(r,ath_id)
        stations.append(r)
    for r in stations:   # sets already recorded in the athlete's current session (live page: "Bu antrenman")
        r["session_sets"]=[{k:x[k] for k in ("exercise","set_index","target","actual","recorded_at")}
                           for x in db.session_sets(r["user_id"],r["session_id"])] if r.get("user_id") and r.get("session_id") else []
    samples=db.recent_samples(after)
    if ath_id is not None:
        samples=[p for p in samples if p["station_id"] in allowed]
    return {"stations":stations,"samples":samples,"server_time":now}

COACH_POSTS=("/api/programs/approve","/api/programs/reject","/api/programs/suggest")
class Handler(BaseHTTPRequestHandler):
    server_version="ClimbTrack"
    def log_message(self,fmt,*args):pass
    def is_local(self):return self.client_address[0] in ("127.0.0.1","::1")
    def same_origin(self):
        o=self.headers.get("Origin")
        return o is None or urlparse(o).netloc==self.headers.get("Host","")
    def has_lan_cookie(self):
        if not TOKEN:return False
        for part in self.headers.get("Cookie","").split(";"):
            k,_,v=part.strip().partition("=")
            if k==COOKIE and hmac.compare_digest(v,cookie_value()):return True
        return False
    def session(self):
        return parse_session_cookie(self.headers.get("Cookie",""))
    def effective_role(self):
        s=self.session()
        if s:return (s["r"],s["u"],s.get("n") or s["u"],True)
        if self.has_lan_cookie():return ("coach","coach-lan","Antrenör",True)
        return (None,None,None,False)
    def authed(self):
        if self.is_local():return True
        return self.effective_role()[3]
    def athlete_id(self):
        r,u,_,ok=self.effective_role()
        return u if ok and r=="athlete" else None
    def respond(self,data,status=200,ctype="application/json; charset=utf-8",extra=None):
        body=json.dumps(data,ensure_ascii=False).encode() if isinstance(data,(dict,list)) else data
        self.send_response(status);self.send_header("Content-Type",ctype);self.send_header("Content-Length",str(len(body)))
        self.send_header("Cache-Control","no-store");self.send_header("X-Content-Type-Options","nosniff")
        self.send_header("X-Frame-Options","DENY");self.send_header("Referrer-Policy","no-referrer")
        self.send_header("Content-Security-Policy","default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'")
        for k,v in (extra or {}).items():self.send_header(k,v)
        self.end_headers();self.wfile.write(body)
    def do_GET(self):
        url=urlparse(self.path);q=parse_qs(url.query)
        arg=lambda k,d="":q.get(k,[d])[0]
        if url.path=="/api/me":
            r,u,n,ok=self.effective_role()
            return self.respond({"authenticated":ok,"user_id":u,"role":r,"name":n,"local":self.is_local()})
        if url.path=="/login":
            if TOKEN and hmac.compare_digest(arg("token"),TOKEN):
                return self.respond(b"",302,"text/plain",{"Location":"/","Set-Cookie":f"{COOKIE}={cookie_value()}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"})
            time.sleep(1)   # slow down guessing
            return self.respond({"error":"Invalid token"},403)
        if not self.authed():
            return self.respond("<!DOCTYPE html><meta charset=utf-8><p>ClimbTrack: bu cihazdan izlemek için antrenörün verdiği bağlantıyı açın (…/login?token=…).</p>".encode(),403,"text/html; charset=utf-8")
        ath=self.athlete_id()
        try:
            if url.path=="/":return self.respond((ROOT/"dashboard.html").read_bytes(),ctype="text/html; charset=utf-8")
            if url.path.startswith("/static/"):
                name=url.path[len("/static/"):]
                if not re.fullmatch(r"[a-z0-9_.-]{1,64}",name) or ".." in name:return self.respond({"error":"Not found"},404)
                f=STATIC/name
                if not f.is_file():return self.respond({"error":"Not found"},404)
                ctype={"js":"text/javascript; charset=utf-8","css":"text/css; charset=utf-8","txt":"text/plain; charset=utf-8"}.get(name.rsplit(".",1)[-1],"application/octet-stream")
                return self.respond(f.read_bytes(),ctype=ctype)
            if url.path=="/api/live":return self.respond(live_payload(int(arg("after","0") or 0),ath))
            if url.path=="/api/status":
                source=arg("source","bench")
                if source not in db.SOURCES:raise ValueError("Invalid source")
                lv=db.get_live();sts=db.all_live();rows=db.station_sets(source,None,40)
                if ath is not None:
                    rows=[r for r in rows if r["user_id"]==ath]
                    sts=[_sanitize_station(r,ath) for r in sts]
                    lv=_sanitize_station(lv,ath) if lv else {}
                return self.respond({"counts":db.counts(),"live":lv,"stations":sts,"rows":rows,"local":self.is_local()})
            if url.path=="/api/athletes":
                if ath is not None:return self.respond({"athletes":[a for a in athletes.athlete_cards() if a["user_id"]==ath]})
                return self.respond({"athletes":athletes.athlete_cards()})
            if url.path=="/api/athlete":
                u=ath if ath is not None and not arg("user") else arg("user")
                if ath is not None and u!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond(athletes.overview(u))
            if url.path=="/api/programs":
                u=ath if ath is not None and not arg("user") else arg("user")
                if ath is not None and u!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                # athletes see only programs their coach approved and sent, never pending AI proposals
                return self.respond(planner.coach_view(u,include_proposal=ath is None))
            if url.path=="/api/history/users":
                source=arg("source","synthetic")
                if source not in SOURCE_GROUPS:raise ValueError("Invalid source")
                us=db.source_users(SOURCE_GROUPS[source])
                if ath is not None:us=[u for u in us if u["user_id"]==ath]
                return self.respond({"source":source,"users":us})
            if url.path=="/api/history":
                if ath is not None and arg("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond(history(arg("user"),arg("exercise","pushup"),arg("source","synthetic")))
            if url.path=="/api/compare":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                return self.respond(compare([u for u in arg("users").split(",") if u],arg("exercise","pushup"),arg("source","synthetic")))
            if url.path=="/api/users":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                return self.respond({"users":db.users()})
            if url.path=="/api/blynk":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                return self.respond(BLYNK.status() if BLYNK else {"enabled":False})
            if url.path=="/api/dataset":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                return self.respond(dataset())
            if url.path=="/api/coach":
                if ath is not None and arg("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond(coach(arg("mode","demo"),arg("user"),arg("exercise","pushup")))
            if url.path=="/api/replay/sets":
                rs=db.replay_sets(arg("source","bench"))
                if ath is not None:rs=[s for s in rs if s["user_id"]==ath]
                return self.respond({"sets":rs})
            if url.path=="/api/replay":
                sid=int(arg("set_id","0"))
                if ath is not None:
                    row=db.set_row(sid)
                    if row is not None and row["user_id"]!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond(replay(sid))
            if url.path=="/api/limits":
                if ath is not None and arg("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond({"limits":db.get_limits(db.check_user_id(arg("user")),_ex(arg("exercise","pushup")))})
            if url.path=="/api/plans":
                if ath is not None:return self.respond({"programs":planner.programs(ath)})
                u=arg("user");return self.respond({"programs":planner.programs(db.check_user_id(u) if u else None)})
            if url.path=="/api/plans/limits":
                if ath is not None:
                    if arg("user") and arg("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                    return self.respond({"limits":planner.get_limits(ath)})
                return self.respond({"limits":planner.get_limits(db.check_user_id(arg("user")))})
            if url.path=="/api/capacity":
                if ath is not None:
                    if arg("user") and arg("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                    return self.respond(capacity_now(ath,arg("mode","demo")))
                return self.respond(capacity_now(db.check_user_id(arg("user")),arg("mode","demo")))
            if url.path=="/api/capacity/metrics":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                return self.respond(capacity_metrics(arg("mode","demo")))
            if url.path=="/api/metrics":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                mode=arg("mode","demo")
                if mode not in MODES:raise ValueError("Invalid mode")
                path=ART/f"{mode}_metrics.json"
                return self.respond(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"warning":"Model not trained","models":{}})
            if url.path=="/api/motion/metrics":
                if ath is not None:return self.respond({"error":"Bu alan yalnızca antrenör içindir"},403)
                src=arg("source","bench")
                if src not in ("bench","sensor"):raise ValueError("Invalid source")
                path=ART/f"motion_{src}_metrics.json"
                rep=json.loads(path.read_text()) if path.exists() else {"status":"not trained"}
                rep["labelled_now"]=motion_model.label_counts(src)
                return self.respond(rep)
            return self.respond({"error":"Not found"},404)
        except ValueError as e:return self.respond({"error":str(e)},400)
    def do_POST(self):
        path=urlparse(self.path).path
        ath=self.athlete_id()
        s=self.session()
        if path!="/api/ingest" and not self.same_origin():
            return self.respond({"error":"Yetki yok"},403)
        if path=="/api/logout":
            return self.respond({"ok":True},200,extra={"Set-Cookie":f"{SESSION_COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
        if path=="/api/ingest":
            if not TOKEN or not hmac.compare_digest(self.headers.get("X-ClimbTrack-Token",""),TOKEN):
                return self.respond({"error":"Unauthorized"},403)
        elif path=="/api/login":
            pass
        elif ath is not None and path in ("/api/predict","/api/recommend","/api/plans","/api/plans/decide","/api/plans/cancel","/api/plans/resend"):
            pass
        elif s and s["r"]=="coach" and path in ("/api/predict","/api/recommend","/api/plans","/api/plans/cancel","/api/plans/resend")+COACH_POSTS:
            pass
        elif ath is not None and path in COACH_POSTS:
            return self.respond({"error":"Bu işlem yalnızca antrenör içindir"},403)
        elif not self.is_local():
            return self.respond({"error":"Read-only from other devices: changes only on the dashboard PC"},403)
        try:
            length=int(self.headers.get("Content-Length",0))
            limit=65536 if path=="/api/ingest" else 8192
            if length<1 or length>limit:raise ValueError("Invalid request size")
            d=json.loads(self.rfile.read(length))
            if path!="/api/ingest" and not isinstance(d,dict):raise ValueError("Invalid request")
            if path=="/api/login":
                if not self.is_local() and d.get("password")==demo_seed.DEMO_PASSWORD:
                    time.sleep(0.5)
                    return self.respond({"error":"Demo parolası (123) yalnızca panel bilgisayarında geçerlidir"},403)
                u=db.authenticate(d.get("user_id",""),d.get("password","")) if isinstance(d,dict) else None
                if not u:
                    time.sleep(0.5)
                    return self.respond({"error":"Geçersiz kullanıcı adı veya şifre"},403)
                ck=f"{SESSION_COOKIE}={make_session_cookie(u)}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"
                return self.respond({"ok":True,"user_id":u["user_id"],"role":u["role"],"name":u["name"] or u["user_id"]},200,extra={"Set-Cookie":ck})
            if path=="/api/ingest":
                if not isinstance(d,dict):raise ValueError("Invalid message")
                # v1 firmware posted a bare set and expected {"stored":...}; keep that contract.
                if d.get("type")=="set" and d.get("valid") is not True:raise ValueError("Invalid set")
                r=ingest.process(d,INGEST_SOURCE,"wifi")
                return self.respond({"stored":r["stored"],"commands":r["commands"],"note":r["note"]})
            if path=="/api/predict":
                if ath is not None and d.get("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                return self.respond(predict(d))
            if path=="/api/recommend":
                if ath is not None and d.get("user")!=ath:return self.respond({"error":"Yalnızca kendi verilerinizi görebilirsiniz"},403)
                if d.get("save") and not self.is_local():return self.respond({"error":"Bu işlem yalnızca panel bilgisayarında yapılabilir"},403)
                return self.respond(recommend(d))
            if path=="/api/plans":
                if ath is not None:
                    return self.respond(planner.create_program(ath,d["station_id"],d["mode"],d["limits"],ath))
                u=db.check_user_id(d["user"])
                if not db.user_exists(u):raise ValueError("Sporcu bulunamadı")
                actor=self.effective_role()[1] or "coach"
                return self.respond(planner.create_program(u,d["station_id"],d["mode"],d["limits"],actor))
            if path=="/api/programs/approve":
                return self.respond(planner.approve(d["program_id"],d["exercises"],self.effective_role()[1] or "coach"))
            if path=="/api/programs/reject":
                return self.respond(planner.reject(d["program_id"]))
            if path=="/api/programs/suggest":
                u=db.check_user_id(d["user"])
                # the latest device workout; with none yet, the sample history (labelled as such in the proposal)
                p=planner.propose_next(u,None,"coach") or planner.propose_next(u,None,"coach",planner.SAMPLE_SOURCES)
                if p is None:raise ValueError("Bu sporcunun kayıtlı antrenmanı yok: öneri son antrenmana göre hazırlanır")
                return self.respond(p)
            if path=="/api/plans/decide":
                if ath is None:return self.respond({"error":"Yalnızca sporcu kendi önerisini onaylayabilir"},403)
                planner.decide(d["offer_id"],d["decision"],ath,"web")
                return self.respond({"programs":planner.programs(ath)})
            if path=="/api/plans/cancel":
                if ath is not None:return self.respond(planner.cancel_program(d["program_id"],ath))
                return self.respond(planner.cancel_program(d["program_id"]))
            if path=="/api/plans/resend":
                if ath is not None:return self.respond(planner.resend(d["program_id"],ath))
                return self.respond(planner.resend(d["program_id"]))
            if ath is not None and path in ("/api/users","/api/label","/api/train","/api/motion/train","/api/capacity/train"):
                return self.respond({"error":"Bu işlem yalnızca antrenör içindir"},403)
            if path=="/api/capacity/train":
                return self.respond(train_capacity(d.get("mode")))
            if path=="/api/users":
                return self.respond({"user":db.register_card(d["rfid_uid"],d["user_id"],d.get("name") or None,password=d.get("password") or None)})
            if path=="/api/label":
                db.label_set(d["set_id"],d["label"]);return self.respond({"ok":True})
            if path=="/api/train":
                mode=d.get("mode")
                if mode not in MODES:raise ValueError("Invalid mode")
                return self.respond(train(mode))
            if path=="/api/motion/train":
                src=d.get("source")
                if src not in ("bench","sensor"):raise ValueError("Invalid source")
                return self.respond(motion_model.fit(src,ART))
            return self.respond({"error":"Not found"},404)
        except (ValueError,KeyError,TypeError,FileNotFoundError) as e:return self.respond({"error":str(e)},400)
        except Exception as e:return self.respond({"error":str(e)},500)
def lan_addresses():
    import socket
    out=set()
    try:
        s=socket.socket(socket.AF_INET,socket.SOCK_DGRAM);s.connect(("10.255.255.255",1));out.add(s.getsockname()[0]);s.close()
    except OSError:pass
    return sorted(out)
def main():
    global INGEST_SOURCE
    p=argparse.ArgumentParser();p.add_argument("--demo",action="store_true");p.add_argument("--port",type=int,default=8000)
    p.add_argument("--lan",action="store_true",help="listen on the local network (needs CLIMBTRACK_TOKEN)")
    p.add_argument("--ingest-source",choices=["bench","sensor"],default="bench",help="source label for Wi-Fi records")
    p.add_argument("--blynk",action="store_true",help="push station state to Blynk Cloud (needs BLYNK_AUTH_TOKEN; off by default)")
    a=p.parse_args();db.init();db.ensure_default_coach();INGEST_SOURCE=a.ingest_source
    if a.demo:
        print("Synthetic rows imported:",db.import_demo(),flush=True)
        print("Synthetic plan rows imported:",db.import_demo_plan(),flush=True)
        print("Training explicitly marked DEMO models...",flush=True);r=train("demo")
        print(json.dumps({k:v.get("status") for k,v in r["models"].items()}),flush=True)
        print("Training DEMO capacity models (Random Forest Regressor)...",flush=True);rc=train_capacity("demo")
        print(json.dumps({k:v.get("status") for k,v in rc["models"].items()}),flush=True)
        rs=demo_seed.seed()
        if rs["seeded"]:print(f"Yerel demo kuruldu: {rs['sample_sets']} örnek set (U01, U02), başlangıç programları {rs['programs']}",flush=True)
        else:print("Yerel demo daha önce kurulmuş: örnek kayıtlar tekrar eklenmedi, mevcut kayıtlar korundu.",flush=True)
        print("Giriş (yalnızca bu bilgisayar): User 1 · User 2 · Coach — parola 123",flush=True)
    if a.lan and len(TOKEN)<12:p.error("Set CLIMBTRACK_TOKEN (at least 12 characters) before using --lan")
    host="0.0.0.0" if a.lan else "127.0.0.1"
    print(f"Open http://127.0.0.1:{a.port} — SQLite: {db.DB}",flush=True)
    if a.lan:
        for ip in lan_addresses():print(f"Coach devices (same Wi-Fi): http://{ip}:{a.port}/login?token=<CLIMBTRACK_TOKEN>   ESP32: http://{ip}:{a.port}/api/ingest",flush=True)
    start_blynk(a.blynk)
    try:ThreadingHTTPServer((host,a.port),Handler).serve_forever()
    finally:
        if BLYNK:BLYNK.stop()
def start_blynk(requested):
    """Start the optional Blynk bridge in a background thread. Any problem only disables Blynk, never the server."""
    global BLYNK
    import blynk_bridge
    if not (requested or blynk_bridge.enabled_by_env()):return None
    try:BLYNK=blynk_bridge.from_env()
    except ValueError as e:print("Blynk off:",e,flush=True);return None
    if BLYNK is None:print("Blynk off: BLYNK_AUTH_TOKEN is not set.",flush=True);return None
    print(f"Blynk bridge on: {BLYNK.base}, every {BLYNK.interval:g} s (V0-V9, no personal data)",flush=True)
    return BLYNK.start()
if __name__=="__main__":main()
