"""Blynk bridge checks against a LOCAL MOCK of the Blynk HTTPS batch-update API (no real cloud connection is made):
off by default, V0-V9 mapping, stale/invalid values never shown as live, no personal data, only changed pins,
failures/back-off never raise or block, token never exposed, coach-only status endpoint."""
import datetime,json,os,sys,tempfile,threading,time,urllib.error,urllib.request
from pathlib import Path
from urllib.parse import urlparse,parse_qs
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,app,blynk_bridge as bb

TOKEN="test-device-token-not-real"
calls=[];mode={"status":200,"delay":0}
class MockBlynk(BaseHTTPRequestHandler):
    def log_message(self,*a):pass
    def do_GET(self):
        u=urlparse(self.path);q={k:v[0] for k,v in parse_qs(u.query).items()}
        time.sleep(mode["delay"])
        calls.append((u.path,q))
        ok=u.path=="/external/api/batch/update" and q.get("token")==TOKEN and mode["status"]==200
        body=b"" if ok else b'{"error":{"message":"Invalid token."}}'
        self.send_response(200 if ok else (mode["status"] if mode["status"]!=200 else 400))
        self.send_header("Content-Length",str(len(body)));self.end_headers();self.wfile.write(body)
mock=ThreadingHTTPServer(("127.0.0.1",0),MockBlynk);threading.Thread(target=mock.serve_forever,daemon=True).start()
MOCK=f"http://127.0.0.1:{mock.server_port}"

def iso(sec_ago):return (datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=sec_ago)).isoformat()

with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"b.sqlite";app.ART=Path(tmp)/"artifacts";db.init()
    db.register_card("62685B51","U01","Ayşe Yılmaz")

    # 1) off by default: no token / no flag -> no bridge, app status says disabled
    assert bb.from_env({})is None and not bb.enabled_by_env({}) and app.BLYNK is None
    assert app.start_blynk(False) is None and app.BLYNK is None
    old=os.environ.pop("BLYNK_AUTH_TOKEN",None)
    try:assert app.start_blynk(True) is None and app.BLYNK is None   # flag without token: stays off, no crash
    finally:
        if old is not None:os.environ["BLYNK_AUTH_TOKEN"]=old
    assert bb.interval_from_env({})==15 and bb.interval_from_env({"BLYNK_INTERVAL_S":"30"})==30
    assert bb.interval_from_env({"BLYNK_INTERVAL_S":"1"})==5 and bb.interval_from_env({"BLYNK_INTERVAL_S":"abc"})==15
    for bad in ("http://example.com","http://blynk.cloud"):
        try:bb.BlynkBridge(TOKEN,bad,read_rows=list)
        except ValueError:pass
        else:raise AssertionError("plain http to a remote server accepted: "+bad)
    assert bb.BlynkBridge(TOKEN,"fra1.blynk.cloud",read_rows=list).base=="https://fra1.blynk.cloud"

    # 2) payload rules
    now=time.time()
    run1={"station_id":1,"updated_at":iso(0.5),"status":"RUN","state":"RUN","armed":1,"exercise":"pushup","distance":23.46,"sensor_ok":1,
          "reps":7,"hold_longest":0,"target":10,"user_id":"U01","name":"Ayşe Yılmaz","user_name":"Ayşe Yılmaz","rfid_uid":"62685B51"}
    plank2={"station_id":2,"updated_at":iso(0.3),"status":"RUN","state":"RUN","armed":1,"exercise":"plank","distance":30.0,"sensor_ok":1,
          "reps":0,"hold_longest":12.34,"target":30,"user_id":"U02","rfid_uid":"E0544558"}
    p=bb.build_payload([run1,plank2])
    assert list(p)==[f"V{i}" for i in range(10)],p
    assert p["V0"]=="Şınav" and p["V1"]==23.5 and p["V2"]==7 and p["V3"]==10 and p["V4"]=="SET SÜRÜYOR",p
    assert p["V5"]=="Plank" and p["V7"]==12.3 and p["V8"]==30.0 and p["V9"]=="SET SÜRÜYOR",p
    blob=json.dumps(p,ensure_ascii=False)
    for secret in ("62685B51","E0544558","U01","U02","Ayşe","Yılmaz"):assert secret not in blob,secret   # no personal data
    # invalid measurement: not shown as a valid distance
    p=bb.build_payload([{**run1,"sensor_ok":0,"distance":None}]);assert p["V1"]==-1 and p["V4"]=="SENSÖR YOK",p
    p=bb.build_payload([{**run1,"distance":999}]);assert p["V1"]==-1 and p["V4"]=="SENSÖR YOK",p
    # stale (older than 2.5 s) or bridge closed: offline, every number -1
    for row in ({**run1,"updated_at":iso(10)},{**run1,"status":"DISCONNECTED"}):
        p=bb.build_payload([row]);assert [p[k] for k in ("V0","V1","V2","V3","V4")]==["-",-1,-1,-1,"BAĞLANTI YOK"],p
    p=bb.build_payload([]);assert p["V4"]==p["V9"]=="BAĞLANTI YOK"              # never seen
    p=bb.build_payload([{**run1,"state":"REST","status":"REST"}]);assert p["V2"]==0 and p["V4"]=="DİNLENME",p

    # 3) batch update against the mock: one request with all pins, then nothing while unchanged
    rows=[run1,plank2]
    br=bb.BlynkBridge(TOKEN,MOCK,interval=15,read_rows=lambda:[{**r,"updated_at":iso(0.2)} for r in rows])
    assert TOKEN not in repr(br) and TOKEN not in json.dumps(br.status())
    assert br.tick()=="sent" and len(calls)==1
    path,q=calls[-1];assert path=="/external/api/batch/update" and set(q)=={"token",*bb.ALL_PINS},q
    assert q["V0"]=="Şınav" and q["V1"]=="23.5" and q["V4"]=="SET SÜRÜYOR"
    assert br.tick()=="unchanged" and br.tick()=="unchanged" and len(calls)==1    # no unnecessary requests
    rows[0]={**run1,"reps":8,"distance":20.0}
    assert br.tick()=="sent" and len(calls)==2 and set(calls[-1][1])=={"token","V1","V2"},calls[-1]   # only changed pins

    # 4) failures: HTTP error, wrong token, unreachable server, slow server -> no exception, back-off, retry later
    rows[0]={**run1,"reps":9};mode["status"]=500
    assert br.tick()=="error" and br.status()["last_error"]=="HTTP 500" and br.next_delay()==30
    assert br.tick()=="error" and br.next_delay()==60
    mode["status"]=200
    assert br.tick()=="sent" and calls[-1][1]["V2"]=="9" and br.next_delay()==15       # retried change delivered
    bad=bb.BlynkBridge("wrong-token",MOCK,read_rows=lambda:rows)
    assert bad.tick()=="error" and "token" in bad.status()["last_error"]
    dead=bb.BlynkBridge(TOKEN,"http://127.0.0.1:9",read_rows=lambda:rows)             # nothing listens on port 9
    assert dead.tick()=="error" and dead.failures==1
    broken=bb.BlynkBridge(TOKEN,MOCK,read_rows=lambda:1/0);assert broken.tick()=="error"   # database error: no crash
    capped=bb.BlynkBridge(TOKEN,MOCK,read_rows=list);capped.failures=10;assert capped.next_delay()==bb.MAX_BACKOFF_S==300

    # 5) background thread does not block the caller; the dashboard API keeps answering while Blynk is slow
    mode["delay"]=1.5;rows[0]={**run1,"reps":10}
    br.interval=5;t0=time.time();br.start();assert time.time()-t0<0.2
    db.live_station(1,user_id="U01",exercise="pushup",state="RUN",distance=21.0,sensor_ok=1,target=10)
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    t0=time.time();lv=json.loads(urllib.request.urlopen(base+"/api/live").read());assert time.time()-t0<1.0 and lv["stations"][0]["distance"]==21.0
    time.sleep(1.8);mode["delay"]=0
    # 6) status endpoint: disabled -> {"enabled":false}; enabled -> counters, never the token; athletes refused
    assert json.loads(urllib.request.urlopen(base+"/api/blynk").read())=={"enabled":False}
    app.BLYNK=br
    st=json.loads(urllib.request.urlopen(base+"/api/blynk").read())
    assert st["enabled"] and st["running"] and TOKEN not in json.dumps(st) and st["ok_requests"]>=3,st
    class Athlete(app.Handler):
        def is_local(self):return False
        def effective_role(self):return ("athlete","U01","Ayşe",True)
    srv2=ThreadingHTTPServer(("127.0.0.1",0),Athlete);threading.Thread(target=srv2.serve_forever,daemon=True).start()
    try:urllib.request.urlopen(f"http://127.0.0.1:{srv2.server_port}/api/blynk")
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError("athlete could read Blynk status")
    # 7) stop: stations marked offline in Blynk (old values must not look live)
    n=len(calls);br.stop()
    assert len(calls)==n+1 and calls[-1][1]["V4"]=="BAĞLANTI YOK" and calls[-1][1]["V9"]=="BAĞLANTI YOK" and calls[-1][1]["V1"]=="-1"
    app.BLYNK=None
    for s_ in (server,srv2,mock):s_.shutdown();s_.server_close()

# 8) the token is not in tracked source files; secrets files are ignored
src="".join((ROOT/f).read_text(encoding="utf-8") for f in ("blynk_bridge.py","app.py","BLYNK_KURULUM.md"))
assert "BLYNK_AUTH_TOKEN" in src and ".env" in (ROOT/".gitignore").read_text(encoding="utf-8")
print("PASS (MOCK Blynk API, no real cloud): off by default, V0-V9 batch update, stale/invalid never live, no personal data, "
      "only changed pins, failures/back-off without blocking, token hidden, coach-only status, offline on stop")
