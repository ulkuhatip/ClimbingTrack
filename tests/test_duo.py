"""Two-station integration checks (no hardware):
1) v1 database migration (old pullup/hang CHECK, single-row live_state) keeps records.
2) END-TO-END: the JSON lines printed by the two-station firmware simulation (tests/duo_sim.cpp, saved in
   tests/fixtures/duo_sim_output.jsonl, regenerated when g++ is available) go through the real USB bridge into SQLite.
   Sets, live rows and samples of station 1 and station 2 must not mix.
3) Wi-Fi batch ingest (token) and USB duplicates. 4) Replay, comparison, labels, motion model.
5) AI target suggestion stays inside user limits. 6) LAN viewing: token login, cookie, read-only.
"""
import contextlib,json,sqlite3,subprocess,sys,tempfile,threading,types,urllib.request,urllib.error,runpy,builtins,shutil
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,app,ingest
FIX=ROOT/"tests"/"fixtures"/"duo_sim_output.jsonl"

def regenerate_fixture(tmp):
    """Rebuild the firmware simulation and capture its JSON output (skipped without g++)."""
    if not shutil.which("g++"):return False
    exe=Path(tmp)/"duo_sim"
    r=subprocess.run(["g++","-std=c++17","-Itests/stub","-Ifirmware/climbtrack_duo","tests/duo_sim.cpp","-o",str(exe)],cwd=ROOT,capture_output=True,text=True)
    if r.returncode:print(r.stderr[-2000:]);raise AssertionError("duo_sim build failed")
    out=subprocess.run([str(exe)],capture_output=True,text=True,timeout=120)
    assert out.returncode==0,out.stdout[-2000:]
    FIX.write_text("".join(l+"\n" for l in out.stdout.splitlines() if l.startswith("{")),encoding="utf-8")
    return True

with tempfile.TemporaryDirectory() as tmp:
    # ---- 1) migration ----
    db.DB=Path(tmp)/"v1.sqlite"
    with contextlib.closing(sqlite3.connect(db.DB)) as c, c:
        c.executescript("""CREATE TABLE users(user_id TEXT PRIMARY KEY,name TEXT,rfid_uid TEXT);
        CREATE TABLE sessions(user_id TEXT NOT NULL,session_id TEXT NOT NULL,PRIMARY KEY(user_id,session_id));
        CREATE TABLE sets(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT NOT NULL,session_id TEXT NOT NULL,set_index INTEGER NOT NULL CHECK(set_index>0),
          exercise TEXT NOT NULL CHECK(exercise IN ('pullup','hang')),target REAL NOT NULL,actual REAL NOT NULL,rest_before_s REAL NOT NULL,
          source TEXT NOT NULL,recorded_at TEXT NOT NULL,rest_measured INTEGER,UNIQUE(user_id,session_id,exercise,set_index,source));
        CREATE TABLE live_state(id INTEGER PRIMARY KEY CHECK(id=1),distance REAL,reps INTEGER,hang REAL,status TEXT NOT NULL,updated_at TEXT NOT NULL);
        INSERT INTO users(user_id) VALUES('U09');INSERT INTO sessions VALUES('U09','old');
        INSERT INTO sets(user_id,session_id,set_index,exercise,target,actual,rest_before_s,source,recorded_at,rest_measured) VALUES('U09','old',1,'pullup',5,6,90,'bench','2026-01-01T00:00:00+00:00',1);""")
    db.init();db.init()
    r=db.rows("bench",extra=True);assert len(r)==1 and r[0]["exercise"]=="pullup" and r[0]["rest_measured"]==1 and r[0]["station_id"] is None
    assert db.insert({"user_id":"U09","session_id":"new","set_index":1,"exercise":"squat","target":10,"actual":9,"rest_before_s":60,"station_id":2},"bench")

    # ---- 2) firmware simulation output -> USB bridge -> SQLite ----
    db.DB=Path(tmp)/"duo.sqlite";app.ART=Path(tmp)/"artifacts";db.init()
    print("fixture regenerated from firmware simulation:",regenerate_fixture(tmp))
    db.register_card("62685B51","U01","User 1");db.register_card("E0544558","U02","Ayşe")
    lines=[l.encode()+b"\n" for l in FIX.read_text(encoding="utf-8").splitlines()]
    n_live=sum(b'"type":"live"' in l for l in lines)
    written=[]
    class FakeSerial:
        is_open=True
        def __init__(self,*a,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):FakeSerial.is_open=False
        def write(self,b):written.append(b.decode())
        def readline(self):
            if lines:return lines.pop(0)
            raise KeyboardInterrupt
    sys.modules["serial"]=types.SimpleNamespace(Serial=FakeSerial,SerialException=OSError)
    old_input=builtins.input;builtins.input=lambda *a:(_ for _ in ()).throw(EOFError())
    sys.argv=["usb_bridge.py","--port","FAKE","--quiet"]
    try:runpy.run_path(str(ROOT/"usb_bridge.py"),run_name="__main__")
    finally:builtins.input=old_input
    # RFID replies: known cards -> CARD n uid user name; the unknown card -> CARDUNKNOWN
    assert "CARD 1 62685B51 U01 User 1\n" in written and "CARD 2 E0544558 U02 Ayse\n" in written,written
    assert "CARDUNKNOWN 2 A1B2C3D4\n" in written,written
    sets=db.station_sets("bench")
    s1=[s for s in sets if s["station_id"]==1];s2=[s for s in sets if s["station_id"]==2]
    assert len(s1)==1 and len(s2)==1,sets          # the invalid set (sensor lost) was NOT stored
    assert s1[0]["user_id"]=="U01" and s1[0]["exercise"]=="pushup" and s1[0]["actual"]==3
    assert s2[0]["user_id"]=="U02" and s2[0]["exercise"]=="plank" and s2[0]["actual"]>6
    m1=json.loads(s1[0]["metrics"]);m2=json.loads(s2[0]["metrics"])
    assert m1["full_reps"]==3 and m1["half_reps"]==1 and m1["cal"]==[32.0,18.0] and len(m1["reps"])==4
    assert m2["hold_breaks"]==1 and m2["cal"]==[12.0,45.0]
    # live rows: one per station, right user each
    lv={r["station_id"]:r for r in db.all_live()}
    assert lv[1]["user_id"]=="U01" and lv[2]["user_id"]=="U02" and lv[2]["exercise"]=="plank"
    assert lv[1]["status"]=="DISCONNECTED"         # bridge closed
    # samples: never mixed between stations
    with db.connect() as c:
        bad=c.execute("SELECT count(*) FROM samples WHERE (station_id=1 AND user_id='U02') OR (station_id=2 AND user_id='U01')").fetchone()[0]
        per=dict(c.execute("SELECT station_id,count(*) FROM samples GROUP BY station_id").fetchall())
    assert bad==0 and per[1]>50 and per[2]>50,per
    # replay of each set uses only its own station's samples (station 1 moved 5-34 cm, station 2 stood at 30/31/80 cm)
    r1=app.replay(s1[0]["id"]);r2=app.replay(s2[0]["id"])
    d1={d for _,d in r1["samples"] if d is not None};d2={d for _,d in r2["samples"] if d is not None}
    assert d1 and max(d1)<=34 and min(d1)>=5,d1
    assert d2 and d2<={30.0,31.0,80.0},d2
    assert r1["samples"][0][0]==0 and r1["samples"][-1][0]>8 and r1["cal"]==[32.0,18.0]
    assert 17.0 in d1                                  # the bottom of the push-ups is in the replay
    print(f"bridge: {n_live} live msgs -> samples {per}, sets st1={s1[0]['actual']} st2={s2[0]['actual']}")

    # ---- 3) Wi-Fi batch ingest + duplicate protection ----
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    def get(p):return json.loads(urllib.request.urlopen(base+p).read())
    def post(p,data,headers={}):
        r=urllib.request.Request(base+p,data=json.dumps(data).encode(),headers={"Content-Type":"application/json",**headers},method="POST")
        return json.loads(urllib.request.urlopen(r).read())
    app.TOKEN="lan-test-token-123"
    dup=json.loads([l for l in FIX.read_text().splitlines() if '"type":"set"' in l and '"station_id":2' in l][0])
    live2={"type":"live","station_id":2,"seq":1,"ms":900000,"boot":"BEEF","user_id":"U02","rfid_uid":"E0544558","name":"","exercise":"squat",
           "session_id":"S2-BEEF-01","set_index":1,"state":"RUN","armed":True,"repetition_count":1,"half_reps":0,"target":12,"elapsed_time":3.1,
           "rest_time":None,"rest_plan":60,"hold_time":None,"hold_longest":0,"in_position":False,"distance":55.0,"sensor_ok":True,"cal":[80,50],
           "samples":[[899840,60.0],[899920,55.0],[899920,55.0]]}
    db.register_card("AABBCCDD","U05","Deniz")
    r=post("/api/ingest",{"type":"batch","messages":[live2,dup,{"type":"rfid","station_id":1,"uid":"AABBCCDD"},{"type":"rfid","station_id":1,"uid":"E0544558"}]},{"X-ClimbTrack-Token":app.TOKEN})
    # Wi-Fi reply carries the card owner back to the ESP32; U02 is running a set on station 2 -> no CARD for station 1
    assert r["commands"]==["CARD 1 AABBCCDD U05 Deniz"],r
    assert get("/api/live")["stations"][1]["exercise"]=="squat"
    assert len(db.station_sets("bench"))==2                      # the same set over Wi-Fi + USB stored once
    try:post("/api/ingest",{"type":"batch","messages":[]},{"X-ClimbTrack-Token":"wrong"})
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError("bad token accepted")
    # athlete busy on station 1 (RUN, fresh) -> card at station 2 gets no CARD command
    db.live_station(1,user_id="U01",state="RUN")
    assert ingest.process({"type":"rfid","station_id":2,"uid":"62685B51"},"bench")["commands"]==[]
    # ---- 4) API: live, replay, compare, labels, motion model ----
    lv=get("/api/live");assert [s["station_id"] for s in lv["stations"]]==[1,2] and lv["samples"]
    rs=get("/api/replay/sets?source=bench")["sets"];assert {s["station_id"] for s in rs}=={1,2}
    rp=get(f"/api/replay?set_id={s1[0]['id']}");assert rp["set"]["user_id"]=="U01" and len(rp["samples"])>50
    try:get("/api/replay/sets?source=synthetic")
    except urllib.error.HTTPError as e:assert e.code==400
    cmpd=get("/api/compare?source=bench&exercise=pushup&users=U01,U02")
    assert [u["user"] for u in cmpd["users"]]==["U01","U02"] and cmpd["users"][0]["summary"]["sets"]==1 and cmpd["users"][1]["summary"]["sets"]==0
    assert post("/api/label",{"set_id":s1[0]["id"],"label":"duzgun"})["ok"]
    assert get("/api/motion/metrics?source=bench")["labelled_now"]=={"duzgun":1}
    assert post("/api/motion/train",{"source":"bench"})["status"].startswith("insufficient")
    # enough labelled desk sets (made-up metrics, bench source in a temp DB) -> the second model trains
    import random;rnd=random.Random(3)
    for i in range(30):
        lab=["duzgun","yarim","hizli"][i%3];u=f"T{i%5}"
        rt={"duzgun":2.0,"yarim":1.4,"hizli":0.7}[lab]+rnd.uniform(-.2,.2);rom={"duzgun":13,"yarim":7,"hizli":12}[lab]+rnd.uniform(-1,1)
        db.insert({"user_id":u,"session_id":f"m{i}","set_index":1,"exercise":"pushup","target":8,"actual":8,"rest_before_s":60,"station_id":1+i%2,
                   "metrics":{"full_reps":8 if lab!="yarim" else 2,"half_reps":0 if lab!="yarim" else 6,"rep_time_mean_s":rt,"rep_time_std_s":.1,
                              "rom_mean_cm":rom,"rom_std_cm":.5,"tempo_rpm":60/rt,"consistency":90,"set_duration_s":rt*8,"invalid_ratio":0.01}},"bench")
        db.label_set([s for s in db.station_sets("bench",None,200) if s["session_id"]==f"m{i}"][0]["id"],lab)
    mm=post("/api/motion/train",{"source":"bench"});assert mm["status"]=="trained" and len(mm["random_forest"]["confusion_matrix"])==3,mm
    try:db.label_set(1,"fake")
    except ValueError:pass
    else:raise AssertionError("bad label accepted")
    # ---- 5) AI on four exercises + suggestion inside limits ----
    assert db.import_demo()==1152
    rep=post("/api/train",{"mode":"demo"});assert {k for k,v in rep["models"].items() if v["status"]=="trained"}=={"pushup","squat","plank","hang"}
    for ex in ("pushup","squat","plank","hang"):
        p=post("/api/predict",dict(mode="demo",user="D01",exercise=ex,target=20,rest=90,set_index=2));assert 0<=p["model_score"]<=1
    rec=post("/api/recommend",dict(mode="demo",user="D01",exercise="plank",rest=90,set_index=2,min_target=20,max_target=60,max_step_pct=15,min_score=0.6,save=True))
    last=rec["analysis"]["last_target"]
    assert all(20<=c["target"]<=60 and abs(c["target"]-last)<=last*0.15+1e-6 for c in rec["candidates"]),rec
    assert 20<=rec["suggested_target"]<=60 and get("/api/limits?user=D01&exercise=plank")["limits"]["max_target"]==60
    recr=post("/api/recommend",dict(mode="demo",user="D01",exercise="pushup",rest=90,set_index=2,min_target=5,max_target=40,max_step_pct=25,min_score=0.5))
    assert all(float(c["target"]).is_integer() for c in recr["candidates"])   # repetitions are whole numbers
    try:post("/api/recommend",dict(mode="demo",user="D01",exercise="plank",rest=90,set_index=2,min_target=60,max_target=20,max_step_pct=15,min_score=0.6))
    except urllib.error.HTTPError as e:assert e.code==400
    else:raise AssertionError("inverted limits accepted")
    # ---- dashboard + static files ----
    html=urllib.request.urlopen(base+"/").read().decode()
    assert "three.module.min.js" in html and "gerçek 3D iskelet takibi değil" in html
    assert urllib.request.urlopen(base+"/static/three.module.min.js").status==200
    for bad in ("/static/../db.py","/static/%2e%2e/db.py","/static/nope.js"):
        try:urllib.request.urlopen(base+bad)
        except urllib.error.HTTPError as e:assert e.code==404
        else:raise AssertionError(bad)
    server.shutdown();server.server_close()
    # ---- 6) LAN viewing: other devices need the token, then read-only ----
    class Remote(app.Handler):
        def is_local(self):return False
    rs_=ThreadingHTTPServer(("127.0.0.1",0),Remote);threading.Thread(target=rs_.serve_forever,daemon=True).start()
    rb=f"http://127.0.0.1:{rs_.server_port}"
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self,*a,**k):return None
    op=urllib.request.build_opener(NoRedirect)
    for path in ("/","/api/live","/api/status?source=bench"):
        try:urllib.request.urlopen(rb+path)
        except urllib.error.HTTPError as e:assert e.code==403
        else:raise AssertionError("LAN access without token: "+path)
    try:op.open(rb+"/login?token=nope")
    except urllib.error.HTTPError as e:assert e.code==403
    try:op.open(rb+"/login?token="+app.TOKEN);raise AssertionError("no redirect")
    except urllib.error.HTTPError as e:
        assert e.code==302;ck=e.headers["Set-Cookie"];assert "HttpOnly" in ck and "SameSite=Strict" in ck
    cookie=ck.split(";")[0]
    req=lambda p,data=None:urllib.request.Request(rb+p,data=data,headers={"Cookie":cookie,"Content-Type":"application/json"},method="POST" if data else "GET")
    assert urllib.request.urlopen(req("/api/live")).status==200
    hdr=urllib.request.urlopen(req("/")).headers;assert hdr["X-Frame-Options"]=="DENY" and "default-src 'self'" in hdr["Content-Security-Policy"]
    try:urllib.request.urlopen(req("/api/train",b'{"mode":"demo"}'))
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError("LAN viewer could train")
    rs_.shutdown();rs_.server_close()
    print("PASS: v1 migration, firmware-sim -> USB bridge -> SQLite (2 stations, no mixing), samples/replay, Wi-Fi batch + duplicates, "
          "busy-athlete rule, compare, labels + motion model, 4-exercise RF + limited target suggestion, LAN token/cookie/read-only")
