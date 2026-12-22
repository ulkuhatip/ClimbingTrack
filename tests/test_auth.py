"""Login and role checks over real HTTP: every route without login, athlete isolation, forged ids, other-site requests,
PC-only actions, logout/expiry, brute-force lock, ESP32 token scope."""
import json,re,sys,tempfile,threading,urllib.error,urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auth,db,app,planner
from auth_helper import cookie
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**k):return None
OP=urllib.request.build_opener(NoRedirect)
def call(base,path,ck=None,data=None,**headers):
    h={"Content-Type":"application/json",**{k.replace("_","-"):v for k,v in headers.items()}}
    if ck:h["Cookie"]=ck
    r=urllib.request.Request(base+path,data=None if data is None else json.dumps(data).encode(),headers=h,method="GET" if data is None else "POST")
    try:
        with OP.open(r) as x:return x.status,x.read().decode()
    except urllib.error.HTTPError as e:return e.code,e.read().decode()

with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"a.sqlite";app.ART=planner.ART=Path(tmp)/"art";db.init();app.TOKEN="esp-token-123456"
    db.register_card("62685B51","U01","Birinci");db.register_card("E0544558","U02","İkinci")
    def add(user,i,source="bench"):
        db.insert(dict(user_id=user,session_id="s1",set_index=i,exercise="pushup",target=10,actual=8+i,rest_before_s=60,station_id=1),source)
        db.add_samples([dict(source=source,station_id=1,user_id=user,session_id="s1",exercise="pushup",set_index=i,state="RUN",boot="ABCD",device_ms=(100000 if user=="U02" else 0)+1000*i+80*k,distance=30-k) for k in range(5)])
    for u in ("U01","U02"):
        for i in (1,2):add(u,i)
    for n,p,r,u in (("hoca","coach-pass-1","coach",None),("ayse","ayse-pass-1","athlete","U01"),("mert","mert-pass-1","athlete","U02")):auth.set_account(n,p,r,u)
    with db.connect() as c:
        assert not any("pass-1" in str(tuple(r)) for r in c.execute("SELECT * FROM accounts"))      # no plain password stored
    class Remote(app.Handler):
        def is_local(self):return False
    servers=[ThreadingHTTPServer(("127.0.0.1",0),h) for h in (app.Handler,Remote)]
    for s in servers:threading.Thread(target=s.serve_forever,daemon=True).start()
    base,lan=(f"http://127.0.0.1:{s.server_port}" for s in servers)
    coach,ayse,mert=cookie(base,"hoca","coach-pass-1"),cookie(base,"ayse","ayse-pass-1"),cookie(base,"mert","mert-pass-1")

    # Route list is taken from app.py itself, so a route added later is checked too.
    routes=sorted(set(re.findall(r'"(/api/[a-z/]+)"',(ROOT/"app.py").read_text(encoding="utf-8")))-{"/api/"})
    assert len(routes)>30,routes
    # 1) no session: nothing, also on the PC itself
    for r in routes:
        assert call(base,r)[0]==401,r
        if r not in ("/api/login","/api/ingest"):assert call(base,r,data={"a":1})[0]==401,r
    assert call(base,"/")[0]==302 and call(base,"/login")[0]==200 and call(base,"/static/dashboard.js")[0]==302
    assert call(base,"/api/me","ct_session=forged")[0]==401
    # the ESP32 token opens only /api/ingest
    assert call(base,"/api/live",X_ClimbTrack_Token=app.TOKEN)[0]==401 and call(base,"/login?token="+app.TOKEN)[0]==200
    assert call(base,"/api/ingest",coach,{"type":"live"})[0]==403

    # 2) athlete: every route outside /api/my is refused, for reading and writing
    for r in routes:
        if r.startswith("/api/my/") or r in ("/api/me","/api/login","/api/logout","/api/ingest"):continue
        for path in (r,r+"?user=U02&users=U01,U02&source=bench&set_id=3"):assert call(base,path,ayse)[0]==403,path
        assert call(base,r,ayse,{"user":"U01","user_id":"U01","mode":"demo","username":"x"})[0]==403,r
    assert "Sporcu paneli" in call(base,"/",ayse)[1] and "Antrenör paneli" in call(base,"/",coach)[1]
    assert call(base,"/static/dashboard.js",ayse)[0]==403 and call(base,"/static/athlete.js",ayse)[0]==200

    # 3) an id in the request never changes whose data is returned
    s,b=call(base,"/api/my/history?source=bench&exercise=pushup&user=U02&user_id=U02",ayse);assert s==200 and json.loads(b)["user"]=="U01"
    assert json.loads(call(base,"/api/my/info?user=U02",ayse)[1])["user_id"]=="U01"
    mine=json.loads(call(base,"/api/my/replay/sets?source=bench&user=U02",ayse)[1])["sets"];assert len(mine)==2 and {x["user_id"] for x in mine}=={"U01"}
    other=json.loads(call(base,"/api/my/replay/sets?source=bench",mert)[1])["sets"][0]["id"]
    assert call(base,f"/api/my/replay?set_id={mine[0]['id']}",ayse)[0]==200
    foreign,missing=call(base,f"/api/my/replay?set_id={other}",ayse),call(base,"/api/my/replay?set_id=9999",ayse)
    assert foreign==missing and foreign[0]==400                                                    # does not reveal that the set exists
    assert call(base,f"/api/replay?set_id={other}",coach)[0]==200

    # 4) programs: own only; the coach creates but cannot approve
    L={"pushup":planner.DEFAULT_LIMITS["pushup"]}
    s,b=call(base,"/api/plans",coach,dict(user="U02",station_id=1,mode="bench",limits=L));p2=json.loads(b);assert s==200,b
    assert p2["created_by"]=="hoca" and p2["status"]=="proposed";oid=p2["offers"][0]["id"]
    assert call(base,"/api/plans",coach,dict(user="U77",station_id=1,mode="bench",limits=L))[0]==400            # typo creates no athlete
    assert call(base,"/api/my/decide",coach,dict(offer_id=oid,decision="accept"))[0]==404
    for path,d in (("/api/my/decide",dict(offer_id=oid,decision="accept",user="U02",user_id="U02")),("/api/my/cancel",dict(program_id=p2["id"])),("/api/my/resend",dict(program_id=p2["id"]))):
        assert call(base,path,ayse,d)[0]==400,path
    assert json.loads(call(base,"/api/my/programs",ayse)[1])["programs"]==[] and planner.get_program(p2["id"])["status"]=="proposed"
    s,b=call(base,"/api/my/program",ayse,dict(user="U02",user_id="U02",station_id=2,mode="bench",limits=L));assert s==200 and json.loads(b)["user_id"]=="U01"
    s,b=call(lan,"/api/my/decide",mert,dict(offer_id=oid,decision="accept"));assert s==200 and planner.get_program(p2["id"])["status"]=="active"
    assert {p["user_id"] for p in json.loads(call(base,"/api/plans",coach)[1])["programs"]}=={"U01","U02"}

    # 5) other devices: a coach may read and plan, but PC-only actions stay on the PC
    assert call(lan,"/api/plans",coach)[0]==200
    for r in app.LOCAL_ONLY:assert call(lan,r,coach,{"mode":"demo"})[0]==403,r
    assert call(lan,"/api/recommend",coach,{"save":True})[0]==403
    # 6) requests started by another web site are refused
    assert call(base,"/api/plans/cancel",coach,dict(program_id=p2["id"]),Origin="http://evil.example")[0]==403
    assert call(base,"/api/login",None,dict(username="hoca",password="coach-pass-1"),Origin="http://evil.example")[0]==403
    assert call(base,"/api/plans/resend",coach,dict(program_id=p2["id"]),Origin=base)[0]==200
    # 7) logout, password change and expiry end sessions
    x=cookie(base,"mert","mert-pass-1");assert call(base,"/api/me",x)[0]==200
    call(base,"/api/logout",x,{});assert call(base,"/api/me",x)[0]==401 and call(base,"/api/me",mert)[0]==200
    auth.set_account("mert","mert-pass-2","athlete","U02");assert call(base,"/api/me",mert)[0]==401
    with db.connect() as c:c.execute("UPDATE web_sessions SET expires=1 WHERE username='ayse'")
    assert call(base,"/api/me",ayse)[0]==401
    # 8) wrong passwords: same answer for unknown names, lock after 5
    assert call(base,"/api/login",None,dict(username="mert",password="nope"))==call(base,"/api/login",None,dict(username="nobody",password="nope"))
    for _ in range(4):assert call(base,"/api/login",None,dict(username="mert",password="nope"))[0]==401
    assert call(base,"/api/login",None,dict(username="mert",password="mert-pass-2"))[0]==429
    for bad in (dict(username="x1y",password="short",role="coach"),dict(username="ikinci",password="long-enough",role="athlete",user_id="U01"),dict(username="abc",password="long-enough",role="admin")):
        assert call(base,"/api/accounts",coach,bad)[0]==400,bad
    assert call(base,"/api/accounts/remove",coach,dict(username="hoca"))[0]==400
    for s in servers:s.shutdown();s.server_close()
print(f"PASS: {len(routes)} API routes refuse anonymous and athlete access, own data only, coach cannot approve, PC-only actions, foreign origin, logout/expiry, login lock")
