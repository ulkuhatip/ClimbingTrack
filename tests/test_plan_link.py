"""Two-way protocol: the real firmware source (compiled with fake Arduino files, tests/plan_sim.cpp) talks to the real
ingest.py/planner.py. Covers offer -> accept/reject on device -> SQLite -> APPLY -> next set, lost messages, wrong station,
apply during a running set, user change, reboot, old firmware, and the Wi-Fi reply. Needs g++. NOT a test on a real ESP32."""
import json,shutil,subprocess,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,ingest,planner
if not shutil.which("g++"):print("SKIP: g++ not found");sys.exit(0)

class Clock:                       # planner's resend timer follows the simulated ESP32 time
    t=1e6
    def time(self):return Clock.t
planner.time=Clock()
LIM=dict(min_target=2,max_target=10,max_step_pct=50,min_sets=3,max_sets=3,min_rest_s=30,max_rest_s=120)

class Device:
    """Fake serial cable between the simulated ESP32 and ingest.process."""
    def __init__(s,exe,seed=1):
        s.p=subprocess.Popen([str(exe),str(seed)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,bufsize=1)
        s.drop_down=s.drop_up=lambda x:False;s.sent=[];s.notes=[];s.msgs=[];s.read()
    def read(s):
        lines=[]
        while True:
            l=s.p.stdout.readline()
            assert l,"simulation ended unexpectedly"
            l=l.rstrip("\n")
            if l==".":return lines
            lines.append(l)
    def raw(s,line):
        s.p.stdin.write(line+"\n");s.p.stdin.flush();return s.read()
    def do(s,line):
        out=s.raw(line);value=None;todo=[]
        for l in out:
            if l.startswith("#"):value=l[1:]
            elif l.startswith("{"):todo.append(json.loads(l))
        for d in todo:s.up(d)
        return value
    def up(s,d):
        s.msgs.append(d)
        if s.drop_up(d):return
        try:r=ingest.process(d,"bench","usb")
        except (ValueError,KeyError,TypeError) as e:s.notes.append("REJECTED "+str(e));return
        if r["note"]:s.notes.append(r["note"])
        for c in r["commands"]:
            s.sent.append(c)
            if not s.drop_down(c):s.do("CMD "+c)
    def run(s,ms):
        for _ in range(max(1,ms//200)):
            Clock.t+=.2;s.do("RUN 200")
    def close(s):s.p.stdin.close();s.p.wait(5);s.p.stdout.close()
    def rep(s,st=1):
        for d in (30,26,22,17,17,22,26,31,34,34,34):s.do(f"DIST {st} {d}");s.run(200)
    def push_set(s,n):
        s.do("DIST 1 34");s.do("CMD S1 START");s.run(600)
        for _ in range(n):s.rep()
        s.do("CMD S1 STOP");s.run(400)
def prog():return planner.programs("U01")[0]

with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"p.sqlite";db.init();exe=Path(tmp)/"plan_sim"
    b=subprocess.run(["g++","-std=c++17","-Itests/stub","-Ifirmware/climbtrack_duo","tests/plan_sim.cpp","-o",str(exe)],cwd=ROOT,capture_output=True,text=True)
    assert b.returncode==0,b.stderr[-3000:]
    db.register_card("62685B51","U01","User 1");db.register_card("E0544558","U02","User 2")
    d=Device(exe,1)
    # ---- 1) offer is shown only to the right athlete at the right station ----
    for i,t in ((1,4),(2,9)):db.insert(dict(user_id="U01",session_id="old",set_index=i,exercise="pushup",target=t,actual=4,rest_before_s=60),"bench")
    p=planner.create_program("U01",1,"bench",{"pushup":dict(LIM)},"coach")
    assert p["status"]=="proposed" and [i["target"] for i in p["items"]]==[3,3,3]
    d.do("CMD S1 USER U02");d.run(1000);assert not any(c.startswith("OFFER") for c in d.sent)       # someone else is there
    d.do("CMD S1 USER U01");d.run(1000)
    assert d.do("SHOW 1")=="1 U01 pushup 3 75 1 3 P",d.do("SHOW 1")
    assert d.do("SHOW 2").startswith("none")
    n=len([c for c in d.sent if c.startswith("OFFER ")]);d.run(6000)
    assert len([c for c in d.sent if c.startswith("OFFER ")])==n==1                                  # confirmed: not repeated
    assert prog()["offers"][0]["delivery"]=="shown"
    # target is NOT changed before approval
    assert d.do("STATE 1").split()[2]=="10"
    # ---- 2) forged / mismatching replies are refused ----
    good=dict(type="offer_reply",offer_id=1,station_id=1,boot="ABCD",user_id="U01",exercise="pushup",decision="accept")
    for bad in ({"station_id":2},{"user_id":"U02"},{"exercise":"squat"},{"offer_id":99},{"decision":"maybe"}):
        try:ingest.process({**good,**bad},"bench")
        except ValueError:pass
        else:raise AssertionError(bad)
    try:ingest.process({**good,"type":"target_applied","target":3,"rest_s":75,"ok":True},"bench")
    except ValueError:pass
    else:raise AssertionError("applied before approval")
    assert prog()["status"]=="proposed"
    # ---- 3) accept on the device; the first reply and the first APPLY are lost ----
    lost={"up":0,"down":0}
    def du(m):
        if m["type"]=="offer_reply" and not lost["up"]:lost["up"]=1;return True
    def dd(c):
        if c.startswith("APPLY") and not lost["down"]:lost["down"]=1;return True
    d.drop_up,d.drop_down=du,dd
    assert d.do("ACCEPT 1")=="1" and d.do("ACCEPT 1")=="0"                                          # second press does nothing
    assert d.do("SHOW 1")=="none 1" and prog()["status"]=="proposed"                                # waiting for the PC
    d.run(8000)
    assert lost=={"up":1,"down":1} and prog()["status"]=="active"
    assert d.do("STATE 1")=="U01 pushup 3 75 IDLE" and d.do("SHOW 1")=="none 0"
    assert prog()["offers"][0]["delivery"]=="applied" and prog()["offers"][0]["via"]=="device"
    # ---- 4) target met -> next approved set without a new question ----
    d.push_set(3);d.run(3000);p=prog()
    assert p["items"][0]["status"]=="met" and p["items"][0]["actual"]==3 and p["offers"][-1]["kind"]=="next" and p["offers"][-1]["delivery"]=="applied"
    # ---- 5) target missed -> new offer; the old target stays until the athlete agrees ----
    d.push_set(1);d.run(3000);p=prog();o=p["offers"][-1]
    assert p["items"][1]["status"]=="missed" and o["kind"]=="change" and o["status"]=="pending"
    assert (o["target"],o["rest_s"])==(2,90) and p["items"][2]["target"]==3 and o["changes"][0]["old_target"]==3
    assert d.do("SHOW 1")==f"{o['id']} U01 pushup 2 90 3 3 C" and d.do("STATE 1").split()[2]=="3"
    # web approval while a set is running on the device -> applied only after that set... which consumes the last item
    assert d.do("ACCEPT 1")=="1";d.run(3000);p=prog()
    assert p["items"][2]["target"]==2 and d.do("STATE 1").split()[2:4]==["2","90"]
    d.push_set(2);assert prog()["status"]=="completed"
    with db.connect() as c:assert [tuple(r) for r in c.execute("SELECT offer_id,decision,via FROM approvals ORDER BY id")]==[(1,"accept","device"),(o["id"],"accept","device")]
    # ---- 6) reject on the device ----
    p=planner.create_program("U01",1,"bench",{"squat":dict(LIM)},"coach");d.run(1000)
    assert d.do("SHOW 1").split()[2]=="squat" and d.do("REJECT 1")=="1";d.run(1000)
    assert prog()["status"]=="rejected" and d.do("SHOW 1")=="none 0" and d.do("STATE 1").split()[1]=="pushup"
    # ---- 7) approved on the web while a set runs: queued, then applied for the next set ----
    p=planner.create_program("U01",1,"bench",{"squat":dict(LIM)},"coach");d.run(1000)
    d.do("DIST 1 34");d.do("CMD S1 START");d.run(600)
    planner.decide(p["offers"][0]["id"],"accept","U01","web")
    d.run(30000);assert prog()["offers"][0]["delivery"]=="queued" and d.do("STATE 1").split()[1]=="pushup"   # never changes a running set
    d.rep();d.do("CMD S1 STOP");d.run(3000)
    assert prog()["offers"][0]["delivery"]=="applied" and d.do("STATE 1").split()[1]=="squat" and prog()["items"][0]["status"]=="pending"
    # ---- 8) another athlete used the station in between -> target is sent again when U01 returns ----
    d.do("CMD S1 USER U02");d.run(400);d.do("CMD S1 EX plank");d.run(2000);assert d.do("STATE 1").split()[1]=="plank"
    d.do("CMD S1 USER U01");d.run(3000);assert d.do("STATE 1").split()[:3]==["U01","squat",f"{prog()['items'][0]['target']:g}"]
    # ---- 9) ESP32 reboot (new boot id) -> target is sent again ----
    d.close();d=Device(exe,2);d.do("CMD S1 USER U01");d.run(3000)
    assert d.do("STATE 1").split()[1]=="squat"
    # ---- 10) web rejection/cancel removes an offer that is on the screen, even if its first confirmation was lost ----
    p2=planner.create_program("U01",1,"bench",{"plank":{**LIM,"min_target":5,"max_target":20}},"coach")
    d.drop_up=lambda m:m["type"]=="offer_ack"
    d.run(1000);assert d.do("SHOW 1").split()[2]=="plank"
    planner.decide(p2["offers"][0]["id"],"reject","U01","web");d.drop_up=lambda m:False
    d.do("ACCEPT 1");d.run(8000);assert d.do("SHOW 1")=="none 0" and planner.get_program(p2["id"])["status"]=="rejected"
    assert [x["status"] for x in planner.programs("U01") if x["id"]==p["id"]]==["active"]           # running program untouched
    planner.cancel_program(p["id"]);d.close()
    # ---- 11) old firmware without plan support: limited retries, no endless traffic; resend starts again ----
    p=planner.create_program("U02",2,"bench",{"hang":dict(LIM)},"coach");got=[]
    for _ in range(100):Clock.t+=1;got+=planner.device_commands(2,"U02","0001")
    assert len(got)==planner.MAX_ATTEMPTS and planner.get_program(p["id"])["offers"][0]["delivery"]=="failed"
    assert planner.device_commands(1,"U02","0001")==[] and planner.device_commands(2,"U01","0001")==[]
    planner.resend(p["id"]);cmds=planner.device_commands(2,"U02","0001");assert cmds and cmds[0].startswith("OFFER ")
    # ---- 12) command length fits the firmware buffers (Wi-Fi 96, USB 128) with the longest user id ----
    longest=f"OFFER 9999999 1 {'U'*32} pushup 100 600 8 32 P";assert len(longest)<96
    print("PASS: offer/accept/reject/apply on simulated firmware, lost messages, queued apply, user change, reboot, mismatch refusal, old firmware")
