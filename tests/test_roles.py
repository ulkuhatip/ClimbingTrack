"""Role-based authentication & authorization checks (no hardware):
- password hashing/verification, default coach account, athlete accounts
- /api/login, /api/me, /api/logout cookie lifecycle (HttpOnly, SameSite=Strict)
- coach session can access all endpoints and both live stations
- athlete session can access ONLY own data (live station, samples, history, replay, AI Coach, predict/recommend)
  and gets 403 on other users' data and coach-only endpoints.
"""
import json,sys,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,app,ingest

with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"roles.sqlite";app.ART=Path(tmp)/"artifacts"
    db.init();db.ensure_default_coach()
    assert db.import_demo()==1152
    assert db.authenticate("coach","wrong") is None
    assert db.authenticate("coach","coach123")["role"]=="coach"
    assert db.authenticate("COACH","coach123")["user_id"]=="coach"
    # register two athletes with passwords
    db.register_card("62685B51","U01","User 1",password="1234")
    db.register_card("E0544558","U02","User 2",password="5678")
    # coach must not appear in db.users() (RFID/athlete list)
    assert all(u["user_id"]!="coach" for u in db.users())
    assert db.authenticate("U01","1234")["role"]=="athlete"
    assert db.authenticate("U01","5678") is None
    db.ensure_athlete_password("D00","1234")
    assert db.authenticate("D00","1234")["role"]=="athlete"
    # ensure_athlete_password does not overwrite an existing password
    db.ensure_athlete_password("U01","9999")
    assert db.authenticate("U01","1234") is not None and db.authenticate("U01","9999") is None

    # seed sets + live samples for both stations
    ingest.process({"type":"live","station_id":1,"seq":1,"ms":1000,"boot":"AA11","user_id":"U01","rfid_uid":"62685B51","name":"User 1",
                    "exercise":"pushup","session_id":"s1","set_index":1,"state":"RUN","armed":True,"repetition_count":5,"half_reps":0,
                    "target":10,"distance":22.0,"sensor_ok":True,"cal":[32,18],"samples":[[920,24.0],[1000,22.0]]},"bench","usb")
    ingest.process({"type":"live","station_id":2,"seq":1,"ms":1000,"boot":"BB22","user_id":"U02","rfid_uid":"E0544558","name":"User 2",
                    "exercise":"squat","session_id":"s2","set_index":1,"state":"RUN","armed":True,"repetition_count":7,"half_reps":1,
                    "target":12,"distance":55.0,"sensor_ok":True,"cal":[80,50],"samples":[[920,60.0],[1000,55.0]]},"bench","usb")
    db.insert({"user_id":"U01","session_id":"s1","set_index":1,"exercise":"pushup","target":10,"actual":9,"rest_before_s":60,"station_id":1},"bench")
    db.insert({"user_id":"U02","session_id":"s2","set_index":1,"exercise":"squat","target":12,"actual":11,"rest_before_s":60,"station_id":2},"bench")
    s1_id=db.station_sets("bench",1)[0]["id"];s2_id=db.station_sets("bench",2)[0]["id"]
    app.train("demo")

    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    def req(method,path,data=None,cookie=None):
        hdr={}
        if cookie:hdr["Cookie"]=cookie
        if data is not None:hdr["Content-Type"]="application/json"
        r=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=hdr,method=method)
        with urllib.request.urlopen(r) as resp:
            return resp.status,json.loads(resp.read()),resp.headers
    def expect_403(method,path,data=None,cookie=None):
        try:req(method,path,data,cookie)
        except urllib.error.HTTPError as e:assert e.code==403,(method,path,e.code);return
        raise AssertionError(f"Expected 403 for {method} {path}")

    # 1) unauthenticated /api/me
    _,me,_=req("GET","/api/me");assert me["authenticated"] is False

    # 2) bad login -> 403
    expect_403("POST","/api/login",{"user_id":"coach","password":"bad"})

    # 3) coach login -> full access
    _,lc,hc=req("POST","/api/login",{"user_id":"coach","password":"coach123"})
    cc=hc["Set-Cookie"];assert "HttpOnly" in cc and "SameSite=Strict" in cc and lc["role"]=="coach"
    coach_ck=cc.split(";")[0]
    _,me_c,_=req("GET","/api/me",cookie=coach_ck);assert me_c["authenticated"] and me_c["role"]=="coach"
    _,lv_c,_=req("GET","/api/live?after=0",cookie=coach_ck)
    assert {s["user_id"] for s in lv_c["stations"]}=={"U01","U02"} and {p["station_id"] for p in lv_c["samples"]}=={1,2}
    assert req("GET","/api/users",cookie=coach_ck)[0]==200
    assert req("GET","/api/dataset",cookie=coach_ck)[0]==200
    assert req("GET","/api/compare?source=bench&exercise=pushup&users=U01,U02",cookie=coach_ck)[0]==200
    assert req("GET","/api/history?user=U02&exercise=squat&source=bench",cookie=coach_ck)[0]==200

    # 4) athlete login (U01) -> strictly isolated to U01
    _,la,ha=req("POST","/api/login",{"user_id":"U01","password":"1234"})
    ath_ck=ha["Set-Cookie"].split(";")[0]
    assert la["role"]=="athlete" and la["user_id"]=="U01"
    _,lv_a,_=req("GET","/api/live?after=0",cookie=ath_ck)
    st1=[s for s in lv_a["stations"] if s["station_id"]==1][0]
    st2=[s for s in lv_a["stations"] if s["station_id"]==2][0]
    assert st1["user_id"]=="U01" and st1["reps"]==5 and st1["distance"]==22.0
    assert st2["user_id"] is None and st2["name"] is None and st2["distance"] is None and st2["reps"]==0 and st2["busy_other"] is True
    assert {p["station_id"] for p in lv_a["samples"]}=={1}

    _,st_a,_=req("GET","/api/status?source=bench",cookie=ath_ck)
    assert [r["user_id"] for r in st_a["rows"]]==["U01"]
    assert [u["user_id"] for u in req("GET","/api/history/users?source=bench",cookie=ath_ck)[1]["users"]]==["U01"]
    assert req("GET","/api/history?user=U01&exercise=pushup&source=bench",cookie=ath_ck)[0]==200
    expect_403("GET","/api/history?user=U02&exercise=squat&source=bench",cookie=ath_ck)
    assert [s["id"] for s in req("GET","/api/replay/sets?source=bench",cookie=ath_ck)[1]["sets"]]==[s1_id]
    assert req("GET",f"/api/replay?set_id={s1_id}",cookie=ath_ck)[0]==200
    expect_403("GET",f"/api/replay?set_id={s2_id}",cookie=ath_ck)
    expect_403("GET","/api/compare?source=bench&exercise=pushup&users=U01,U02",cookie=ath_ck)
    expect_403("GET","/api/users",cookie=ath_ck)
    expect_403("GET","/api/dataset",cookie=ath_ck)
    expect_403("GET","/api/metrics?mode=demo",cookie=ath_ck)
    expect_403("GET","/api/motion/metrics?source=bench",cookie=ath_ck)
    expect_403("GET","/api/coach?mode=demo&user=D00&exercise=pushup",cookie=ath_ck)
    expect_403("GET","/api/limits?user=U02&exercise=pushup",cookie=ath_ck)
    expect_403("POST","/api/users",{"rfid_uid":"11223344","user_id":"U09","name":"X"},cookie=ath_ck)
    expect_403("POST","/api/label",{"set_id":s1_id,"label":"duzgun"},cookie=ath_ck)
    expect_403("POST","/api/train",{"mode":"demo"},cookie=ath_ck)
    expect_403("POST","/api/motion/train",{"source":"bench"},cookie=ath_ck)
    expect_403("POST","/api/predict",dict(mode="demo",user="D00",exercise="pushup",target=10,rest=60,set_index=2),cookie=ath_ck)

    # 5) synthetic athlete D00 can use own AI Coach, predict and recommend
    _,ld,hd=req("POST","/api/login",{"user_id":"D00","password":"1234"})
    d00_ck=hd["Set-Cookie"].split(";")[0]
    assert req("GET","/api/coach?mode=demo&user=D00&exercise=pushup",cookie=d00_ck)[0]==200
    assert req("POST","/api/predict",dict(mode="demo",user="D00",exercise="pushup",target=15,rest=60,set_index=2),cookie=d00_ck)[0]==200
    assert req("POST","/api/recommend",dict(mode="demo",user="D00",exercise="pushup",rest=60,set_index=2,min_target=8,max_target=25,max_step_pct=20,min_score=0.5),cookie=d00_ck)[0]==200
    expect_403("POST","/api/predict",dict(mode="demo",user="D01",exercise="pushup",target=15,rest=60,set_index=2),cookie=d00_ck)

    # 6) logout clears session cookie
    _,_,ho=req("POST","/api/logout",{},cookie=ath_ck)
    assert "Max-Age=0" in ho["Set-Cookie"]

    server.shutdown();server.server_close()
    print("PASS: accounts, password hashing, login/logout cookies, coach full access, athlete strict isolation (live, samples, history, replay, AI, admin 403)")
