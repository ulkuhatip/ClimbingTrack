"""Measured rest checks: DB column + migration, flag values, API output, and the USB bridge
(fake serial port, the same lines the firmware prints: status line with rest=, set JSON with rest_measured)."""
import contextlib,json,sqlite3,sys,tempfile,threading,types,urllib.request,runpy,builtins
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auth_helper,db,app
with tempfile.TemporaryDirectory() as tmp:
    # 1) Migration: a database made before this version (sets without rest_measured) keeps its rows.
    db.DB=Path(tmp)/"old.sqlite";db.init()
    with contextlib.closing(sqlite3.connect(db.DB)) as c, c:
        c.execute("DROP TABLE sets")
        c.execute("CREATE TABLE sets(id INTEGER PRIMARY KEY AUTOINCREMENT,user_id TEXT NOT NULL,session_id TEXT NOT NULL,set_index INTEGER NOT NULL,exercise TEXT NOT NULL,target REAL NOT NULL,actual REAL NOT NULL,rest_before_s REAL NOT NULL,source TEXT NOT NULL,recorded_at TEXT NOT NULL,UNIQUE(user_id,session_id,exercise,set_index,source))")
        c.execute("INSERT INTO sets(user_id,session_id,set_index,exercise,target,actual,rest_before_s,source,recorded_at) VALUES('U01','old',1,'pullup',5,5,90,'bench','2026-01-01T00:00:00+00:00')")
    db.init();db.init()
    assert db.rows("bench",extra=True)[0]["rest_measured"] is None
    # 2) Flag values.
    db.DB=Path(tmp)/"test.sqlite";app.ART=Path(tmp)/"artifacts";db.init()
    base={"type":"set","user_id":"U01","session_id":"r1","exercise":"pullup","target":5,"actual":5,"valid":True}
    assert db.insert({**base,"set_index":1,"rest_before_s":90,"rest_measured":False},"bench")
    assert db.insert({**base,"set_index":2,"rest_before_s":47.36,"rest_measured":True},"bench")
    assert db.insert({**base,"set_index":3,"rest_before_s":60},"bench")          # old firmware: unknown
    got={r["set_index"]:(r["rest_before_s"],r["rest_measured"]) for r in db.rows("bench",extra=True)}
    assert got=={1:(90,0),2:(47.36,1),3:(60,None)},got
    try:db.insert({**base,"set_index":4,"rest_before_s":1,"rest_measured":"maybe"},"bench")
    except ValueError:pass
    else:raise AssertionError("bad rest_measured accepted")
    assert "rest_measured" not in db.rows("bench")[0]          # model/CSV schema unchanged
    assert db.import_demo()==1152 and all(r["rest_measured"] is None for r in db.rows("synthetic",5,extra=True))
    # 3) API: table rows, history and live rest.
    db.live(50.0,3,0.4,"IDLE",rest=12.5)
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    auth_helper.login_as_coach(f"http://127.0.0.1:{server.server_port}")
    get=lambda p:json.loads(urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}{p}").read())
    st=get("/api/status?source=bench")
    assert st["live"]["rest"]==12.5 and {r["set_index"]:r["rest_measured"] for r in st["rows"]}=={1:0,2:1,3:None}
    h=get("/api/history?source=bench&exercise=pullup&user=U01")
    assert [s["rest_measured"] for s in h["sets"]]==[0,1,None]
    assert "Dinlenme (ölçülen / plan)" in urllib.request.urlopen(f"http://127.0.0.1:{server.server_port}/").read().decode()   # live rest tile (per station)
    server.shutdown();server.server_close()
    # 4) USB bridge: lines exactly as tests/firmware_sim.cpp shows the firmware printing them.
    lines=[b"distance=50.0 cm reps=3 hang=0.40 s IDLE rest=4.1\n",
           b"distance=20.0 cm reps=0 hang=0.00 s RUN\n",
           b'{"type":"set","user_id":"U02","session_id":"bench01","set_index":2,"exercise":"pullup","target":3.00,"actual":2.00,"rest_before_s":47.36,"rest_measured":true,"rfid_uid":"","valid":true}\n']
    seen=[]
    class FakeSerial:
        is_open=True
        def __init__(self,*a,**k):pass
        def __enter__(self):return self
        def __exit__(self,*a):FakeSerial.is_open=False
        def write(self,b):pass
        def readline(self):
            seen.append(db.get_live().get("rest"))   # state after the previous line was handled
            if lines:return lines.pop(0)
            raise KeyboardInterrupt
    sys.modules["serial"]=types.SimpleNamespace(Serial=FakeSerial,SerialException=OSError)
    old_input=builtins.input;builtins.input=lambda *a:(_ for _ in ()).throw(EOFError())
    sys.argv=["usb_bridge.py","--port","FAKE"]
    try:runpy.run_path(str(ROOT/"usb_bridge.py"),run_name="__main__")
    finally:builtins.input=old_input
    assert seen[1]==4.1 and seen[2] is None,seen            # live rest shown between sets, cleared in a set
    r=[x for x in db.rows("bench",extra=True) if x["user_id"]=="U02"][0]
    assert r["rest_before_s"]==47.36 and r["rest_measured"]==1
    print("PASS: measured rest column + migration, flag values, API rows/history/live rest, USB bridge rest parsing")
