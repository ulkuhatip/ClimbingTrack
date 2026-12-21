"""Local coach dashboard server (two stations). Standard library HTTP server, no framework.

python app.py --demo                       # local only: http://127.0.0.1:8000
CLIMBTRACK_TOKEN=... python app.py --lan   # also other devices on the same Wi-Fi (read-only, token login)

Security model (class prototype on a trusted hotspot, plain HTTP, not encrypted):
- The PC itself (127.0.0.1) has full access: register cards, train models, label sets.
- Other LAN devices need the token once (/login?token=...), get an HttpOnly cookie and can only VIEW (GET).
- The ESP32 posts to /api/ingest with the X-ClimbTrack-Token header (same token).
"""
import argparse,datetime,hashlib,hmac,json,os,re,secrets,time
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse,parse_qs
import db,ingest
import pandas as pd
from ai import model,motion_model
ROOT=Path(__file__).resolve().parent
ART=ROOT/"artifacts"
STATIC=ROOT/"static"
TOKEN=os.environ.get("CLIMBTRACK_TOKEN","")
INGEST_SOURCE="bench"     # Wi-Fi records default to desk-test source; real data needs an explicit choice
COOKIE="ct_auth"
COOKIE_SECRET=secrets.token_hex(16)   # cookie value is derived from the token with a per-run secret
MODES=("demo","real")

def cookie_value():
    return hmac.new(COOKIE_SECRET.encode(),TOKEN.encode(),hashlib.sha256).hexdigest() if TOKEN else ""
def dataframe(mode):
    return pd.DataFrame(db.rows("synthetic" if mode=="demo" else ["sensor","manual"]),columns=db.COLS)
def train(mode):
    return model.fit(dataframe(mode),mode,ART)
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

class Handler(BaseHTTPRequestHandler):
    server_version="ClimbTrack"
    def log_message(self,fmt,*args):pass
    def is_local(self):return self.client_address[0] in ("127.0.0.1","::1")
    def authed(self):
        if self.is_local():return True
        if not TOKEN:return False
        for part in self.headers.get("Cookie","").split(";"):
            k,_,v=part.strip().partition("=")
            if k==COOKIE and hmac.compare_digest(v,cookie_value()):return True
        return False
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
        if url.path=="/login":
            if TOKEN and hmac.compare_digest(arg("token"),TOKEN):
                return self.respond(b"",302,"text/plain",{"Location":"/","Set-Cookie":f"{COOKIE}={cookie_value()}; HttpOnly; SameSite=Strict; Path=/; Max-Age=43200"})
            time.sleep(1)   # slow down guessing
            return self.respond({"error":"Invalid token"},403)
        if not self.authed():
            return self.respond("<!DOCTYPE html><meta charset=utf-8><p>ClimbTrack: bu cihazdan izlemek için antrenörün verdiği bağlantıyı açın (…/login?token=…).</p>".encode(),403,"text/html; charset=utf-8")
        try:
            if url.path=="/":return self.respond((ROOT/"dashboard.html").read_bytes(),ctype="text/html; charset=utf-8")
            if url.path.startswith("/static/"):
                name=url.path[len("/static/"):]
                if not re.fullmatch(r"[a-z0-9_.-]{1,64}",name) or ".." in name:return self.respond({"error":"Not found"},404)
                f=STATIC/name
                if not f.is_file():return self.respond({"error":"Not found"},404)
                ctype={"js":"text/javascript; charset=utf-8","css":"text/css; charset=utf-8","txt":"text/plain; charset=utf-8"}.get(name.rsplit(".",1)[-1],"application/octet-stream")
                return self.respond(f.read_bytes(),ctype=ctype)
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
    def do_POST(self):
        path=urlparse(self.path).path
        if path=="/api/ingest":
            if not TOKEN or not hmac.compare_digest(self.headers.get("X-ClimbTrack-Token",""),TOKEN):
                return self.respond({"error":"Unauthorized"},403)
        elif not self.is_local():
            return self.respond({"error":"Read-only from other devices: changes only on the dashboard PC"},403)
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
            if path=="/api/predict":return self.respond(predict(d))
            if path=="/api/recommend":return self.respond(recommend(d))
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
    if a.lan and len(TOKEN)<12:p.error("Set CLIMBTRACK_TOKEN (at least 12 characters) before using --lan")
    host="0.0.0.0" if a.lan else "127.0.0.1"
    print(f"Open http://127.0.0.1:{a.port} — SQLite: {db.DB}",flush=True)
    if a.lan:
        for ip in lan_addresses():print(f"Coach devices (same Wi-Fi): http://{ip}:{a.port}/login?token=<CLIMBTRACK_TOKEN>   ESP32: http://{ip}:{a.port}/api/ingest",flush=True)
    ThreadingHTTPServer((host,a.port),Handler).serve_forever()
if __name__=="__main__":main()
