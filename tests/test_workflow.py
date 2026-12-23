"""Classroom workflow, end to end without hardware (the ESP32 side is played by the JSON messages the firmware sends):
1) first start: demo accounts (User 1 / User 2 / Coach, password 123), sample history, starting programs; a second start
   adds nothing and deletes nothing; existing records stay; sample records never mix with device records
2) two athletes train AT THE SAME TIME on two stations: separate sessions, sets stored per athlete
3) RFID logout (event) closes only that athlete's session and creates an AI proposal for the coach; the other athlete
   keeps training; a duplicate logout (USB + Wi-Fi) does not create a second proposal
4) the proposal follows the latest results (improved -> higher target inside the limits, missed -> lower target, longer rest)
   and explains why; the demo model is never presented as a real-athlete model
5) coach edits + approves over HTTP; athletes see only their own approved programs; coach-only actions are refused
6) at the next RFID login the device gets the approved program with one PROG line, until it reports the program id
7) the progression rule on its own (limits, consistency, breaks, sets at the top of the range)"""
import json,re,sys,tempfile,threading,time,urllib.error,urllib.request
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import athletes,db,demo_seed,ingest,planner,app
from ai import capacity_model

def live(st,user,boot,prog,**k):
    d={"type":"live","station_id":st,"seq":1,"ms":1000,"boot":boot,"user_id":user,"rfid_uid":"","name":"","exercise":"pushup",
       "session_id":k.pop("session","")or "","set_index":1,"state":"IDLE","armed":False,"repetition_count":0,"target":10,
       "distance":30.0,"sensor_ok":True,"cal":[32,18],"samples":[[920,30.0]],"set_no":0,"set_total":3}
    if prog is not None:d["prog"]=prog
    d.update(k);return ingest.process(d,"bench","usb")
def login(st,user,session):
    return ingest.process({"type":"event","station_id":st,"event":"user","user_id":user,"rfid_uid":"","session_id":session},"bench","usb")
def logout(st,user,session,channel="usb"):
    return ingest.process({"type":"event","station_id":st,"event":"logout","user_id":user,"session_id":session,"sets":3},"bench",channel)
N=[0]
def set_msg(st,user,session,ex,target,actual,metrics=None,valid=True):
    N[0]+=1
    m={"full_reps":int(actual),"half_reps":0,"rep_time_mean_s":2.0,"consistency":85} if ex in ("pushup","squat") else {"hold_longest_s":actual,"hold_breaks":0}
    m.update(metrics or {})
    return ingest.process({"type":"set","station_id":st,"user_id":user,"rfid_uid":"","session_id":session,"set_index":N[0],"exercise":ex,
                           "target":target,"actual":actual,"rest_before_s":75,"rest_measured":True,"valid":valid,"metrics":m},"bench","usb")
PROG_RE=re.compile(r"PROG ([12]) (\S+) (\d+)((?: (?:pushup|squat|plank|hang):\d:\d+(?:\.\d+)?:\d+(?:\.\d+)?){1,4})")
def parse_prog(line):
    m=PROG_RE.fullmatch(line);assert m and len(line)<160,line        # firmware: sscanf items, Wi-Fi command buffer 160
    items={}
    for it in m[4].split():
        e,n,t,r=it.split(":");items[e]={"sets":int(n),"target":float(t),"rest_s":float(r)}
    return int(m[1]),m[2],int(m[3]),items

with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp);db.DB=tmp/"w.sqlite";planner.ART=app.ART=tmp/"art"
    db.init();db.ensure_default_coach()
    # an earlier real desk record and another athlete exist before the demo setup: they must survive
    db.register_card("AABBCCDD","U05","Deniz")
    db.insert({"user_id":"U05","session_id":"old1","set_index":1,"exercise":"squat","target":10,"actual":9,"rest_before_s":60,"station_id":1},"bench")
    db.import_demo_plan();capacity_model.fit(capacity_model.load_rows("demo"),"demo",planner.ART)   # demo RF regressor (synthetic P..)
    before=db.counts()

    # ---- 1) first start ----
    r=demo_seed.seed();assert r["seeded"] and r["sample_sets"]==2*8*4*3 and len(r["programs"])==2,r
    again=demo_seed.seed();assert again=={"seeded":False}
    after=db.counts();assert after["bench"]==before["bench"]==1 and after["synthetic"]==before["synthetic"]+192,after
    assert db.user_by_uid("62685B51")["user_id"]=="U01" and db.user_by_uid("E0544558")["user_id"]=="U02" and db.user_by_uid("AABBCCDD")["user_id"]=="U05"
    for name,uid,role in (("User 1","U01","athlete"),("user2","U02","athlete"),("Coach","coach","coach"),("U01","U01","athlete")):
        a=db.authenticate(name,"123");assert a and a["user_id"]==uid and a["role"]==role,(name,a)
    assert db.authenticate("coach","coach123") is None                          # demo password replaced the old default once
    ov1=athletes.overview("U01");ov2=athletes.overview("U02")
    assert ov1["summary"]["ornek"]["sessions"]==8 and ov1["summary"]["cihaz"]["sessions"]==0
    assert all(len(ov1["series"][e])==8 for e in athletes.EXERCISES)
    assert {s["origin"] for s in ov1["sessions"]}=={"ornek"}
    for e in athletes.EXERCISES:                                                   # different level, visible progress
        p1,p2=ov1["summary"]["ornek"]["exercises"][e],ov2["summary"]["ornek"]["exercises"][e]
        assert p1["last_best"]>p2["last_best"] and p1["change"]>0,(e,p1,p2)
    s0=ov1["sessions"][-1]["exercises"]["pushup"]["sets"][0]
    assert s0["rep_time_s"] and s0["consistency"] and s0["rom_cm"] and s0["tempo_rpm"] and s0["rest_s"]
    assert ov1["sessions"][-1]["exercises"]["plank"]["sets"][0]["hold_breaks"] is not None
    # sample sets never train a model: the demo models use only D../P.. athletes
    assert not [r for r in capacity_model.load_rows("demo") if r["user_id"] in ("U01","U02")]
    start1=planner.coach_view("U01");p0=start1["active"]
    assert p0 and p0["status"]=="active" and p0["mode"]=="demo" and p0["basis"]["group"]=="ornek"
    assert all("örnek verilerle eğitilmiş" in b["method"] for b in p0["basis"]["exercises"].values()),p0["basis"]   # never "real model"
    P1=p0["prescription"];assert set(P1)==set(planner.EXERCISES)

    # ---- 2) both athletes log in at the same time; the device receives each athlete's program ----
    login(1,"U01","S1-AB12-01");login(2,"U02","S2-AB12-01")
    c=live(1,"U01","AB12",0,session="S1-AB12-01")["commands"];assert len(c)==1,c
    st_,u_,pid,items=parse_prog(c[0]);assert (st_,u_,pid)==(1,"U01",p0["id"]) and items==P1,(items,P1)
    assert live(1,"U01","AB12",0,session="S1-AB12-01")["commands"]==[]            # resend timer (2 s)
    assert live(1,"U01","AB12",None,session="S1-AB12-01")["commands"]==[]         # old firmware without "prog": never PROG
    live(1,"U01","AB12",p0["id"],session="S1-AB12-01")                             # device reports the program -> delivered
    assert planner.get_program(p0["id"])["delivered_at"] and planner.get_program(p0["id"])["delivered_station"]==1
    c2=live(2,"U02","AB12",0,session="S2-AB12-01")["commands"];assert parse_prog(c2[0])[1]=="U02" and c2[0].startswith("PROG 2 U02 ")
    # interleaved sets: U01 beats the push-up target by far, holds the plank; U02 misses squats
    t=P1["pushup"]["target"];P2=planner.coach_view("U02")["active"]["prescription"];ts=P2["squat"]["target"]
    for a in (t+4,t+4,t+3):set_msg(1,"U01","S1-AB12-01","pushup",t,a)
    for a in (ts-3,ts-4,ts-4):set_msg(2,"U02","S2-AB12-01","squat",ts,a)
    for a in (P1["plank"]["target"]+1,)*3:set_msg(1,"U01","S1-AB12-01","plank",P1["plank"]["target"],a)
    assert set_msg(1,"U01","S1-AB12-01","pushup",t,0,valid=False)["stored"] is False   # invalid measurement never stored
    assert len(db.session_sets("U01","S1-AB12-01"))==6 and len(db.session_sets("U02","S2-AB12-01"))==3
    assert all(r["user_id"]=="U01" and r["station_id"]==1 for r in db.session_sets("U01","S1-AB12-01"))

    # ---- 3) U01 logs out with the card: only U01's session closes, a proposal waits for the coach ----
    note=logout(1,"U01","S1-AB12-01")["note"];assert "AI proposal" in note,note
    assert logout(1,"U01","S1-AB12-01","wifi")["note"].endswith("session already closed")
    lv={r["station_id"]:r for r in db.all_live()};assert lv[1]["user_id"] is None and lv[2]["user_id"]=="U02"
    assert db.session_info("U01","S1-AB12-01")["ended_at"] and db.session_info("U02","S2-AB12-01")["ended_at"] is None
    v=planner.coach_view("U01");prop=v["proposal"];assert prop and prop["status"]=="proposed" and v["active"]["id"]==p0["id"]
    with db.connect() as cx:assert cx.execute("SELECT count(*) FROM programs WHERE user_id='U01' AND flow='coach' AND status='proposed'").fetchone()[0]==1
    # ---- 4) the proposal follows the latest results ----
    lim=planner.get_limits("U01")["pushup"];new=prop["prescription"]["pushup"]["target"]
    assert t<new<=min(t*(1+lim["max_step_pct"]/100)+1,t+3,lim["max_target"]),(t,new)          # improved -> higher, bounded
    b=prop["basis"]["exercises"];assert "→" in b["pushup"]["reason"] and "Son antrenman" in b["pushup"]["reason"]
    assert prop["prescription"]["squat"]==P1["squat"] and "yapılmadı" in b["squat"]["reason"]      # not trained -> unchanged
    assert prop["basis"]["group"]=="cihaz" and all("örnek" not in x["method"] for x in b.values())  # device data: rule, no demo model
    assert prop["mode"]=="bench" and prop["source_session"]=="S1-AB12-01" and prop["summary"]
    note=logout(2,"U02","S2-AB12-01")["note"];assert "AI proposal" in note
    p2=planner.coach_view("U02")["proposal"];sq=p2["prescription"]["squat"]
    assert sq["target"]<ts and sq["rest_s"]>P2["squat"]["rest_s"] and sq["target"]>=planner.get_limits("U02")["squat"]["min_target"],sq
    assert "ulaşılamadı" in p2["basis"]["exercises"]["squat"]["reason"]

    # ---- 5) coach reviews over HTTP; athletes see only their own approved programs ----
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    def req(method,path,data=None,cookie=None):
        h={"Content-Type":"application/json"}
        if cookie:h["Cookie"]=cookie
        r=urllib.request.Request(base+path,data=json.dumps(data).encode() if data is not None else None,headers=h,method=method)
        with urllib.request.urlopen(r) as x:return x.status,json.loads(x.read()),x.headers
    def code(method,path,data=None,cookie=None):
        try:return req(method,path,data,cookie)[0]
        except urllib.error.HTTPError as e:return e.code
    def ck(user,pw="123"):return req("POST","/api/login",{"user_id":user,"password":pw})[2]["Set-Cookie"].split(";")[0]
    coach,u1,u2=ck("Coach"),ck("User 1"),ck("User 2")
    _,cv,_=req("GET","/api/programs?user=U01",cookie=coach);assert cv["proposal"]["id"]==prop["id"]
    _,al,_=req("GET","/api/athletes",cookie=coach);assert {a["user_id"] for a in al["athletes"]}>={"U01","U02","U05"} and all(not a["user_id"].startswith(("D","P")) for a in al["athletes"])
    edit={e:dict(x) for e,x in prop["prescription"].items()};edit["pushup"]["target"]=new+1;edit["pushup"]["sets"]=4;edit["hang"]["rest_s"]=150
    assert code("POST","/api/programs/approve",{"program_id":prop["id"],"exercises":edit},cookie=u1)==403      # athletes cannot approve
    assert code("POST","/api/programs/approve",{"program_id":prop["id"],"exercises":{**edit,"pushup":{"sets":9,"target":5,"rest_s":60}}},cookie=coach)==400
    _,ap,_=req("POST","/api/programs/approve",{"program_id":prop["id"],"exercises":edit},cookie=coach)
    assert ap["status"]=="active" and ap["prescription"]["pushup"]=={"sets":4,"target":new+1,"rest_s":edit["pushup"]["rest_s"]}
    assert set(ap["basis"]["coach_edited"])=={"pushup","hang"} and ap["approved_by"]=="coach" and ap["delivered_at"] is None
    assert planner.get_program(p0["id"])["status"]=="completed"                    # previous program closed, kept
    assert code("POST","/api/programs/approve",{"program_id":prop["id"],"exercises":edit},cookie=coach)==400      # not twice
    assert req("POST","/api/programs/reject",{"program_id":p2["id"]},cookie=coach)[1]["status"]=="rejected"
    assert req("POST","/api/programs/suggest",{"user":"U02"},cookie=coach)[1]["status"]=="proposed"           # coach can ask again
    assert code("POST","/api/programs/suggest",{"user":"U05"},cookie=coach)==200   # U05 has a device session (bench)
    _,mine,_=req("GET","/api/programs",cookie=u1);assert mine["active"]["id"]==prop["id"] and mine["proposal"] is None
    assert [h["id"] for h in mine["history"]]==[p0["id"]]
    assert code("GET","/api/programs?user=U02",cookie=u1)==403 and code("GET","/api/athlete?user=U02",cookie=u1)==403
    assert code("POST","/api/programs/suggest",{"user":"U01"},cookie=u1)==403 and code("POST","/api/programs/reject",{"program_id":1},cookie=u2)==403
    _,me,_=req("GET","/api/athletes",cookie=u1);assert [a["user_id"] for a in me["athletes"]]==["U01"]
    _,ov,_=req("GET","/api/athlete",cookie=u1);assert ov["user"]=="U01" and ov["summary"]["cihaz"]["sessions"]==1 and ov["summary"]["ornek"]["sessions"]==8
    assert {s["origin"] for s in ov["sessions"]}=={"ornek","cihaz"} and ov["sessions"][0]["origin"]=="cihaz"     # newest first, labelled
    _,mp,_=req("GET","/api/programs",cookie=u2);assert mp["proposal"] is None                                    # pending proposal hidden
    # live page: U02 trains, U01's station is free; an athlete never sees the other athlete
    login(1,"U01","S1-AB12-02");set_msg(1,"U01","S1-AB12-02","squat",15,15)
    _,lvc,_=req("GET","/api/live",cookie=coach);s1=[s for s in lvc["stations"] if s["station_id"]==1][0]
    assert s1["user_id"]=="U01" and [x["exercise"] for x in s1["session_sets"]]==["squat"]
    _,lv2,_=req("GET","/api/live",cookie=u2);o=[s for s in lv2["stations"] if s["station_id"]==1][0]
    assert o["user_id"] is None and o["session_sets"]==[] and o["session_id"] is None
    # the demo password works only on this PC
    class Remote(app.Handler):
        def is_local(self):return False
    rs=ThreadingHTTPServer(("127.0.0.1",0),Remote);threading.Thread(target=rs.serve_forever,daemon=True).start()
    rq=urllib.request.Request(f"http://127.0.0.1:{rs.server_port}/api/login",data=json.dumps({"user_id":"Coach","password":"123"}).encode(),headers={"Content-Type":"application/json"},method="POST")
    try:urllib.request.urlopen(rq);raise AssertionError("demo password accepted from another device")
    except urllib.error.HTTPError as e:assert e.code==403
    rs.shutdown();rs.server_close()

    # ---- 6) next RFID login: the approved, coach-edited program goes to the device ----
    planner._prog_sent.clear()
    c=live(1,"U01","AB12",0,session="S1-AB12-02")["commands"];_,_,pid,items=parse_prog(c[0])
    assert pid==prop["id"] and items["pushup"]=={"sets":4,"target":new+1,"rest_s":edit["pushup"]["rest_s"]} and items["hang"]["rest_s"]==150
    live(1,"U01","AB12",pid,session="S1-AB12-02");assert planner.get_program(pid)["delivered_at"]
    assert live(1,"U01","AB12",pid,session="S1-AB12-02")["commands"]==[]
    # a device that rebooted (prog 0 again) gets it again
    planner._prog_sent.clear();assert live(1,"U01","CD34",0,session="S1-CD34-01")["commands"][0].startswith(f"PROG 1 U01 {pid} ")
    server.shutdown();server.server_close()

    # ---- 7) the progression rule alone ----
    L=planner.DEFAULT_LIMITS
    def S(target,acts,**m):return [{"target":target,"actual":a,"rest_before_s":60,"metrics":m} for a in acts]
    prev={"sets":3,"target":10,"rest_s":60}
    o,why,_=planner.next_exercise("pushup",prev,S(10,[10,10,10],consistency=80),L["pushup"]);assert o["target"]==11 and "10 → 11" in why
    o,_,_=planner.next_exercise("pushup",{**prev,"rest_s":90},S(10,[14,13,13],consistency=80),L["pushup"]);assert o["target"]==12 and o["rest_s"]==75   # +2, rest shorter
    o,_,_=planner.next_exercise("pushup",prev,S(10,[14,13,13],consistency=80),L["pushup"]);assert o["rest_s"]==60                                 # min_rest_s holds
    o,why,_=planner.next_exercise("pushup",prev,S(10,[13,13,13],consistency=40),L["pushup"]);assert o==prev and "tutarlılığı" in why
    o,_,_=planner.next_exercise("pushup",prev,S(10,[12,12,12]),L["pushup"],estimate=10.4);assert o["target"]==10            # model estimate caps
    o,_,_=planner.next_exercise("pushup",prev,S(10,[6,5,7]),L["pushup"]);assert 8<=o["target"]<=9 and o["rest_s"]==75
    o,_,_=planner.next_exercise("pushup",{"sets":3,"target":5,"rest_s":60},S(5,[2,1,2]),L["pushup"]);assert o["target"]==5     # floor = min_target
    top={"sets":3,"target":25,"rest_s":60};o,why,_=planner.next_exercise("pushup",top,S(25,[27,26,26]),L["pushup"]);assert o["target"]==25 and o["sets"]==4 and "set sayısı" in why
    o,_,_=planner.next_exercise("pushup",{"sets":4,"target":25,"rest_s":60},S(25,[27,26,26,26]),L["pushup"]);assert o["sets"]==4      # max_sets
    o,why,_=planner.next_exercise("plank",{"sets":3,"target":30,"rest_s":60},S(30,[31,32,30],hold_breaks=3),L["plank"]);assert o["target"]==30 and "kopma" in why
    o,_,_=planner.next_exercise("plank",{"sets":3,"target":30,"rest_s":60},S(30,[31,32,30],hold_breaks=0),L["plank"]);assert o["target"]==35
    o,_,_=planner.next_exercise("hang",{"sets":3,"target":6,"rest_s":120},S(6,[9,8,9],hold_breaks=0),L["hang"]);assert o["target"]==8
    o,why,_=planner.next_exercise("squat",prev,S(10,[10,10,9]),L["squat"]);assert o["target"]==10 and o["rest_s"]==75 and "korunuyor" in why
    o,why,_=planner.next_exercise("squat",prev,[],L["squat"]);assert o==prev and "yapılmadı" in why
    for bad in ({"pushup":{"sets":0,"target":5,"rest_s":60}},{"pushup":{"sets":3,"target":5.5,"rest_s":60}},{"plank":{"sets":3,"target":601,"rest_s":60}},
                {"hang":{"sets":3,"target":10,"rest_s":-1}},{"kettlebell":{"sets":3,"target":5,"rest_s":60}},{}):
        try:planner.check_prescription(bad);raise AssertionError(bad)
        except ValueError:pass
print("PASS: demo setup once (accounts 123, sample history kept apart, records preserved), two athletes in parallel, PROG to the device "
      "until reported, logout -> session saved + AI proposal (improved up / missed down, explained), duplicate logout, coach edit + approve, "
      "athlete isolation, demo password only local, next login delivers the approved program, progression rule")
