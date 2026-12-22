"""Integration checks: real SQLite writes, duplicate protection, data isolation and HTTP API."""
import json,sys,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import auth_helper,db,app
with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"test.sqlite";app.ART=Path(tmp)/"artifacts"
    db.init();assert db.import_demo()==1152;assert db.import_demo()==0
    assert db.counts()=={"synthetic":1152}
    d={"type":"set","user_id":"U01","session_id":"demo1","set_index":1,"exercise":"pushup","target":5,"actual":4,"rest_before_s":90,"valid":True}
    assert db.insert(d,"bench");assert not db.insert(d,"bench")
    db.live(25.5,4,2.1,"RUN")
    report=app.train("demo")
    assert report["models"]["pushup"]["status"]=="trained"
    for ex,m in report["models"].items():
        for name in ("random_forest","baseline"):
            cm=m[name]["confusion_matrix"]
            assert len(cm)==2 and all(len(r)==2 for r in cm),(ex,name,cm)
            assert sum(map(sum,cm))==m["test_rows"],(ex,name,cm)
            assert 0<=m[name]["balanced_accuracy"]<=1
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler)
    threading.Thread(target=server.serve_forever,daemon=True).start()
    auth_helper.login_as_coach(f"http://127.0.0.1:{server.server_port}")
    base=f"http://127.0.0.1:{server.server_port}"
    def get(path):return json.loads(urllib.request.urlopen(base+path).read())
    def post(path,data,headers={}):
        r=urllib.request.Request(base+path,data=json.dumps(data).encode(),headers={"Content-Type":"application/json",**headers},method="POST")
        return json.loads(urllib.request.urlopen(r).read())
    assert get("/api/status?source=bench")["rows"][0]["actual"]==4
    assert get("/api/status?source=bench")["live"]["distance"]==25.5
    assert len(get("/api/status?source=sensor")["rows"])==0
    assert get("/api/metrics")["mode"]=="demo"
    assert "confusion_matrix" in get("/api/metrics")["models"]["hang"]["random_forest"]
    users=get("/api/history/users?source=synthetic")["users"]
    assert len(users)==12 and all(u["sets"]==96 for u in users)
    assert [u["user_id"] for u in get("/api/history/users?source=bench")["users"]]==["U01"]
    assert get("/api/history/users?source=real")["users"]==[]
    h=get("/api/history?source=synthetic&exercise=pushup&user=D00")
    assert h["summary"]["all"]["sets"]==96 and len(h["sets"])==24
    assert [r["recorded_at"] for r in h["sets"]]==sorted(r["recorded_at"] for r in h["sets"])
    assert 0<=h["summary"]["pushup"]["success_rate"]<=1
    assert get("/api/history?source=bench&exercise=pushup&user=D00")["sets"]==[]  # sources never mixed
    for bad in ("/api/history?source=synthetic&exercise=pushup&user=x;drop","/api/history?source=all&exercise=pushup&user=D00","/api/history/users?source=all"):
        try:get(bad)
        except urllib.error.HTTPError as e:assert e.code==400
        else:raise AssertionError("Invalid query accepted: "+bad)
    pred=post("/api/predict",dict(mode="demo",user="D00",exercise="pushup",target=6,rest=90,set_index=1))
    assert 0<=pred["model_score"]<=1 and pred["mode"]=="demo"
    app.TOKEN="test-token";d["set_index"]=2
    assert post("/api/ingest",d,{"X-ClimbTrack-Token":"test-token"})["stored"]
    assert not post("/api/ingest",d,{"X-ClimbTrack-Token":"test-token"})["stored"]
    try:post("/api/ingest",d)
    except urllib.error.HTTPError as e:assert e.code==403
    else:raise AssertionError("Unauthorized POST accepted")
    assert db.counts()=={"bench":2,"synthetic":1152}
    assert b"ClimbTrack" in urllib.request.urlopen(base+"/").read()
    server.shutdown();server.server_close()
    print("PASS: SQLite, source isolation, duplicate protection, live state, model training/prediction, confusion matrix, user history API, HTTP ingest/token, dashboard")
