"""Local web server: coach panel (two stations) and athlete panel. Standard library HTTP server, no framework.

python accounts.py setup                   # once: creates the login accounts
python app.py --demo                       # local only: http://127.0.0.1:8000
CLIMBTRACK_TOKEN=... python app.py --lan   # also other devices on the same Wi-Fi

Access rules (class prototype on a trusted hotspot, plain HTTP, not encrypted). Checked here, not in the browser:
- Everyone logs in (accounts: auth.py), also on the PC itself. No session -> /login or 401.
- coach: all pages and data. Card registration, model training, set labels and accounts only on the dashboard PC.
- athlete: only the athlete page and /api/my/*. The athlete's user_id comes from the session, never from the request.
- The ESP32 posts to /api/ingest with the X-ClimbTrack-Token header. This token opens nothing else.
"""
import argparse,datetime,hmac,json,os,re,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import auth,db,ingest,planner
import pandas as pd
from ai import capacity_model,model,motion_model
ROOT=Path(__file__).resolve().parent
ART=ROOT/"artifacts"
STATIC=ROOT/"static"
TOKEN=os.environ.get("CLIMBTRACK_TOKEN","")
INGEST_SOURCE="bench"     # Wi-Fi records default to desk-test source; real data needs an explicit choice
COOKIE="ct_session"
MODES=("demo","real")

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
def replay(set_id,user=None):
    """user: only sets of this athlete (same answer for a foreign and a missing set)."""
    r=db.set_row(int(set_id))
    if r is None or (user is not None and r["user_id"]!=user):raise ValueError("Unknown set")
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
def live_payload(after):
    st={r["station_id"]:r for r in db.all_live()}
    now=time.time();stations=[];rates=db.sample_rates()
    for i in db.STATIONS:
        r=st.get(i,{"station_id":i})
        age=None
        if r.get("updated_at"):
            try:age=round(now-datetime.datetime.fromisoformat(r["updated_at"]).timestamp(),2)
            except ValueError:age=None
        r["age_s"]=age
        r["connected"]=age is not None and age<2.5 and r.get("status")!="DISCONNECTED"
        r["rate_hz"]=rates.get(i,0.0)
        stations.append(r)
    return {"stations":stations,"samples":db.recent_samples(after),"server_time":now}

PLAN_SOURCE={"demo":"synthetic","bench":"bench","real":"real"}
def athlete_info(user):
    """What the athlete page needs first: name and how many own sets exist per data group."""
    return {"user_id":user,"name":db.user_name(user),"limits":planner.get_limits(user),
            "sets":{k:len(db.user_sets(user,SOURCE_GROUPS[k])) for k in ("synthetic","bench","real")}}
def capacity_now(user,mode):
    """Estimated capacity for the next first set of each exercise. basis tells whether a model or the simple rule was used."""
    if mode not in PLAN_SOURCE:raise ValueError("Invalid mode")
    out={}
    for e,l in planner.get_limits(user).items():
        c=planner.capacity(user,e,mode,[((l["min_rest_s"]+l["max_rest_s"])/2,1)])
        out[e]={"basis":c["basis"],"note":c["note"],"n_history":c["n_history"],"estimate":c["estimates"][0]}
    return {"mode":mode,"exercises":out}

LOCAL_ONLY=("/api/users","/api/label","/api/train","/api/motion/train","/api/capacity/train","/api/accounts","/api/accounts/remove")
ATHLETE_FILES=("athlete.js","figure.js","three.module.min.js","dashboard.css")
PUBLIC_FILES=("login.js","login.css")

class Handler(BaseHTTPRequestHandler):
    server_version="ClimbTrack"
    def log_message(self,fmt,*args):pass
    def is_local(self):return self.client_address[0] in ("127.0.0.1","::1")
    def token(self):
        for part in self.headers.get("Cookie","").split(";"):
            k,_,v=part.strip().partition("=")
            if k==COOKIE:return v
        return ""
    def same_origin(self):
        """Browsers send Origin with every POST; a page from another site must not act with our cookie."""
        o=self.headers.get("Origin")
        return o is None or urlparse(o).netloc==self.headers.get("Host","")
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
        path=url.path;who=auth.session(self.token())
        if path=="/login":
            if who:return self.respond(b"",302,"text/plain",{"Location":"/"})
            return self.page("login.html")
        if path.startswith("/static/") and path[8:] in PUBLIC_FILES:return self.static(path[8:])
        if who is None:
            if path.startswith("/api/"):return self.respond({"error":"Giriş gerekli"},401)
            return self.respond(b"",302,"text/plain",{"Location":"/login"})
        try:
            if path=="/api/me":return self.respond({**who,"local":self.is_local()})
            if who["role"]=="athlete":return self.athlete_get(path,arg,who["user_id"])
            if who["role"]!="coach":return self.respond({"error":"Yetki yok"},403)
            if path=="/":return self.page("dashboard.html")
            if path.startswith("/static/"):return self.static(path[len("/static/"):])
            if path=="/api/plans":
                u=arg("user");return self.respond({"programs":planner.programs(db.check_user_id(u) if u else None)})
            if path=="/api/plans/limits":return self.respond({"limits":planner.get_limits(db.check_user_id(arg("user")))})
            if path=="/api/capacity":return self.respond(capacity_now(db.check_user_id(arg("user")),arg("mode","demo")))
            if path=="/api/capacity/metrics":return self.respond(capacity_metrics(arg("mode","demo")))
            if path=="/api/accounts":return self.respond({"accounts":auth.accounts()})
            if url.path=="/api/live":return self.respond(live_payload(int(arg("after","0") or 0)))
            if url.path=="/api/status":
                source=arg("source","bench")
                if source not in db.SOURCES:raise ValueError("Invalid source")
                return self.respond({"counts":db.counts(),"live":db.get_live(),"stations":db.all_live(),"rows":db.station_sets(source,None,40),"local":self.is_local()})
            if url.path=="/api/history/users":
                source=arg("source","synthetic")
                if source not in SOURCE_GROUPS:raise ValueError("Invalid source")
                return self.respond({"source":source,"users":db.source_users(SOURCE_GROUPS[source])})
            if url.path=="/api/history":return self.respond(history(arg("user"),arg("exercise","pushup"),arg("source","synthetic")))
            if url.path=="/api/compare":return self.respond(compare([u for u in arg("users").split(",") if u],arg("exercise","pushup"),arg("source","synthetic")))
            if url.path=="/api/users":return self.respond({"users":db.users()})
            if url.path=="/api/dataset":return self.respond(dataset())
            if url.path=="/api/coach":return self.respond(coach(arg("mode","demo"),arg("user"),arg("exercise","pushup")))
            if url.path=="/api/replay/sets":return self.respond({"sets":db.replay_sets(arg("source","bench"))})
            if url.path=="/api/replay":return self.respond(replay(arg("set_id","0")))
            if url.path=="/api/limits":
                return self.respond({"limits":db.get_limits(db.check_user_id(arg("user")),_ex(arg("exercise","pushup")))})
            if url.path=="/api/metrics":
                mode=arg("mode","demo")
                if mode not in MODES:raise ValueError("Invalid mode")
                path=ART/f"{mode}_metrics.json"
                return self.respond(json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"warning":"Model not trained","models":{}})
            if url.path=="/api/motion/metrics":
                src=arg("source","bench")
                if src not in ("bench","sensor"):raise ValueError("Invalid source")
                path=ART/f"motion_{src}_metrics.json"
                rep=json.loads(path.read_text()) if path.exists() else {"status":"not trained"}
                rep["labelled_now"]=motion_model.label_counts(src)
                return self.respond(rep)
            return self.respond({"error":"Not found"},404)
        except ValueError as e:return self.respond({"error":str(e)},400)
    def page(self,name):return self.respond((ROOT/name).read_bytes(),ctype="text/html; charset=utf-8")
    def static(self,name):
        if not re.fullmatch(r"[a-z0-9_.-]{1,64}",name) or ".." in name:return self.respond({"error":"Not found"},404)
        f=STATIC/name
        if not f.is_file():return self.respond({"error":"Not found"},404)
        ctype={"js":"text/javascript; charset=utf-8","css":"text/css; charset=utf-8","txt":"text/plain; charset=utf-8"}.get(name.rsplit(".",1)[-1],"application/octet-stream")
        return self.respond(f.read_bytes(),ctype=ctype)
    def athlete_get(self,path,arg,uid):
        """Everything an athlete may read. uid is the user of the session; anything not listed here is refused."""
        if path=="/":return self.page("athlete.html")
        if path.startswith("/static/") and path[8:] in ATHLETE_FILES:return self.static(path[8:])
        if path=="/api/my/info":return self.respond(athlete_info(uid))
        if path=="/api/my/programs":return self.respond({"programs":planner.programs(uid)})
        if path=="/api/my/capacity":return self.respond(capacity_now(uid,arg("mode","real")))
        if path=="/api/my/history":return self.respond(history(uid,arg("exercise","pushup"),arg("source","real")))
        if path=="/api/my/replay/sets":return self.respond({"sets":db.replay_sets(arg("source","bench"),user=uid)})
        if path=="/api/my/replay":return self.respond(replay(arg("set_id","0"),uid))
        return self.respond({"error":"Yetki yok"},403)
    def athlete_post(self,path,d,uid,actor):
        if path=="/api/my/program":return self.respond(planner.create_program(uid,d["station_id"],d["mode"],d["limits"],actor))
        if path=="/api/my/decide":
            planner.decide(d["offer_id"],d["decision"],uid,"web");return self.respond({"programs":planner.programs(uid)})
        if path=="/api/my/cancel":return self.respond(planner.cancel_program(d["program_id"],uid))
        if path=="/api/my/resend":return self.respond(planner.resend(d["program_id"],uid))
        return self.respond({"error":"Yetki yok"},403)
    def login(self,d):
        try:r=auth.login(d["username"],d["password"])
        except PermissionError as e:return self.respond({"error":str(e)},429)
        if r is None:return self.respond({"error":"Kullanıcı adı veya parola yanlış"},401)
        return self.respond(r[1],extra={"Set-Cookie":f"{COOKIE}={r[0]}; HttpOnly; SameSite=Strict; Path=/; Max-Age={auth.SESSION_S}"})
    def do_POST(self):
        path=urlparse(self.path).path
        if path=="/api/ingest":
            if not TOKEN or not hmac.compare_digest(self.headers.get("X-ClimbTrack-Token",""),TOKEN):
                return self.respond({"error":"Unauthorized"},403)
        else:
            if not self.same_origin():return self.respond({"error":"Yetki yok"},403)
            who=auth.session(self.token())
            if who is None and path!="/api/login":return self.respond({"error":"Giriş gerekli"},401)
            if who and who["role"]=="coach" and path in LOCAL_ONLY and not self.is_local():
                return self.respond({"error":"Bu işlem yalnızca panel bilgisayarında yapılabilir"},403)
        try:
            length=int(self.headers.get("Content-Length",0))
            limit=65536 if path=="/api/ingest" else 8192
            if length<1 or length>limit:raise ValueError("Invalid request size")
            d=json.loads(self.rfile.read(length))
            if path=="/api/ingest":
                if not isinstance(d,dict):raise ValueError("Invalid message")
                # v1 firmware posted a bare set and expected {"stored":...}; keep that contract.
                if d.get("type")=="set" and d.get("valid") is not True:raise ValueError("Invalid set")
                r=ingest.process(d,INGEST_SOURCE,"wifi")
                return self.respond({"stored":r["stored"],"commands":r["commands"],"note":r["note"]})
            if not isinstance(d,dict):raise ValueError("Invalid request")
            if path=="/api/login":return self.login(d)
            if path=="/api/logout":
                auth.logout(self.token());return self.respond({"ok":True},extra={"Set-Cookie":f"{COOKIE}=; HttpOnly; SameSite=Strict; Path=/; Max-Age=0"})
            if who["role"]=="athlete":return self.athlete_post(path,d,who["user_id"],who["username"])
            if who["role"]!="coach":return self.respond({"error":"Yetki yok"},403)
            # Coach only from here on. There is no route to answer an offer for the athlete.
            if path=="/api/plans":
                if not db.user_exists(d["user"]):raise ValueError("Sporcu bulunamadı")
                return self.respond(planner.create_program(d["user"],d["station_id"],d["mode"],d["limits"],who["username"]))
            if path=="/api/plans/cancel":return self.respond(planner.cancel_program(d["program_id"]))
            if path=="/api/plans/resend":return self.respond(planner.resend(d["program_id"]))
            if path=="/api/capacity/train":return self.respond(train_capacity(d.get("mode")))
            if path=="/api/accounts":return self.respond({"account":auth.set_account(d["username"],d["password"],d["role"],d.get("user_id") or None)})
            if path=="/api/accounts/remove":
                if str(d["username"]).lower()==who["username"]:raise ValueError("Kendi hesabınızı silemezsiniz")
                return self.respond({"removed":auth.remove(d["username"])})
            if path=="/api/predict":return self.respond(predict(d))
            if path=="/api/recommend":
                if d.get("save") and not self.is_local():return self.respond({"error":"Bu işlem yalnızca panel bilgisayarında yapılabilir"},403)
                return self.respond(recommend(d))
            if path=="/api/users":
                return self.respond({"user":db.register_card(d["rfid_uid"],d["user_id"],d.get("name") or None)})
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
    a=p.parse_args();db.init();INGEST_SOURCE=a.ingest_source
    if a.demo:
        print("Synthetic rows imported:",db.import_demo(),flush=True)
        print("Training explicitly marked DEMO models...",flush=True);r=train("demo")
        print(json.dumps({k:v.get("status") for k,v in r["models"].items()}),flush=True)
        print("Synthetic plan rows imported:",db.import_demo_plan(),flush=True)
        print("Training DEMO capacity models (Random Forest Regressor)...",flush=True);r=train_capacity("demo")
        print(json.dumps({k:v.get("status") for k,v in r["models"].items()}),flush=True)
    if not any(x["role"]=="coach" for x in auth.accounts()):
        print("Henüz antrenör hesabı yok. Başka bir terminalde bir kez çalıştırın:  python accounts.py setup --demo-athlete P00",flush=True)
    if a.lan and len(TOKEN)<12:p.error("Set CLIMBTRACK_TOKEN (at least 12 characters) before using --lan")
    host="0.0.0.0" if a.lan else "127.0.0.1"
    print(f"Open http://127.0.0.1:{a.port} — SQLite: {db.DB}",flush=True)
    if a.lan:
        for ip in lan_addresses():print(f"Phones/tablets (same Wi-Fi): http://{ip}:{a.port}/login   ESP32: http://{ip}:{a.port}/api/ingest",flush=True)
    ThreadingHTTPServer((host,a.port),Handler).serve_forever()
if __name__=="__main__":main()
