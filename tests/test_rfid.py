"""RFID mapping checks: UID normalisation, card registry, old-DB migration, set ingest by card, HTTP API,
and the USB bridge reply to a scanned card (fake serial port, no hardware)."""
import contextlib,json,sqlite3,sys,tempfile,threading,types,urllib.request,urllib.error,runpy,builtins
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import auth_helper,db,app
with tempfile.TemporaryDirectory() as tmp:
    # 1) Migration: a v0.1 database (users without name/rfid_uid) keeps its rows.
    db.DB=Path(tmp)/"old.sqlite"
    with contextlib.closing(sqlite3.connect(db.DB)) as c, c:
        c.executescript("CREATE TABLE users(user_id TEXT PRIMARY KEY);CREATE TABLE live_state(id INTEGER PRIMARY KEY CHECK(id=1),distance REAL,reps INTEGER,hang REAL,status TEXT NOT NULL,updated_at TEXT NOT NULL);INSERT INTO users VALUES('U01');")
    db.init();db.init()
    assert db.register_card("a1:b2:0c:d4","U01","Ayşe")["user_id"]=="U01"
    db.live(10,0,0,"IDLE");db.live_user("U01","A1B20CD4");assert db.get_live()["user_name"]=="Ayşe"
    # 2) Registry rules.
    db.DB=Path(tmp)/"test.sqlite";app.ART=Path(tmp)/"artifacts";db.init()
    assert db.normalize_uid("a1 b2 0c d4")=="A1B20CD4" and db.normalize_uid("04-11-22-33-44-55-66")=="04112233445566"
    for bad in ("","A1B2","XYZ12345","A1B20CD4E"):
        try:db.normalize_uid(bad)
        except ValueError:pass
        else:raise AssertionError(bad)
    db.register_card("A1B20CD4","U01","Ayşe");db.register_card("11223344","U02")
    assert db.user_by_uid("a1b20cd4")=={"user_id":"U01","name":"Ayşe","rfid_uid":"A1B20CD4"}
    db.register_card("A1B20CD4","U03","Mert")            # card moves to U03
    assert db.user_by_uid("A1B20CD4")["user_id"]=="U03"
    assert [u["rfid_uid"] for u in db.users() if u["user_id"]=="U01"]==[None]
    db.register_card("55667788","U01")                   # name kept when re-carding without a name
    assert db.user_by_uid("55667788")["name"]=="Ayşe"
    for args in (("A1B20CD4","bad id"),("A1B20CD4","U09","x"*41)):
        try:db.register_card(*args)
        except ValueError:pass
        else:raise AssertionError(args)
    # 3) Set ingest: card overrides firmware user, unknown card is rejected, empty card ignored.
    s={"type":"set","user_id":"U01","session_id":"r1","set_index":1,"exercise":"pullup","target":5,"actual":5,"rest_before_s":90,"rfid_uid":"A1B20CD4","valid":True}
    assert db.insert(s,"bench") and db.rows("bench")[0]["user_id"]=="U03"
    try:db.insert({**s,"set_index":2,"rfid_uid":"DEADBEEF"},"bench")
    except ValueError as e:assert "Unknown RFID" in str(e)
    else:raise AssertionError("unknown card accepted")
    assert db.insert({**s,"set_index":3,"rfid_uid":""},"bench") and db.rows("bench")[0]["user_id"]=="U01"
    # 4) HTTP API.
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    auth_helper.login_as_coach(f"http://127.0.0.1:{server.server_port}")
    base=f"http://127.0.0.1:{server.server_port}"
    def post(path,data,headers={}):
        r=urllib.request.Request(base+path,data=json.dumps(data).encode(),headers={"Content-Type":"application/json",**headers},method="POST")
        return json.loads(urllib.request.urlopen(r).read())
    assert post("/api/users",{"rfid_uid":"99AABBCC","user_id":"U04","name":"Deniz"})["user"]["name"]=="Deniz"
    assert any(u["user_id"]=="U04" for u in json.loads(urllib.request.urlopen(base+"/api/users").read())["users"])
    try:post("/api/users",{"rfid_uid":"zz","user_id":"U04"})
    except urllib.error.HTTPError as e:assert e.code==400
    else:raise AssertionError("bad uid accepted")
    app.TOKEN="t";assert post("/api/ingest",{**s,"set_index":4,"rfid_uid":"99AABBCC"},{"X-ClimbTrack-Token":"t"})["stored"]
    assert db.rows("bench")[0]["user_id"]=="U04"
    server.shutdown();server.server_close()
    # 5) USB bridge: known card -> CARDUSER/NAME, unknown -> CARD UNKNOWN, set with unknown card not saved.
    lines=[b'{"type":"rfid","uid":"A1B20CD4"}\n',b'{"type":"rfid","uid":"CAFEBABE"}\n',
           (json.dumps({**s,"set_index":9,"rfid_uid":"CAFEBABE"})+"\n").encode(),b'{"type":"rfid","uid":"55667788"}\n']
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
    builtins_input=builtins.input;builtins.input=lambda *a:(_ for _ in ()).throw(EOFError())
    sys.argv=["usb_bridge.py","--port","FAKE"]
    try:runpy.run_path(str(ROOT/"usb_bridge.py"),run_name="__main__")
    finally:builtins.input=builtins_input
    assert written==["CARDUSER U03\n","NAME Mert\n","CARD UNKNOWN\n","CARDUSER U01\n","NAME Ayse\n"],written
    assert not any(r["set_index"]==9 for r in db.rows("bench"))
    assert db.get_live()["user_id"]=="U01" and db.get_live()["status"]=="DISCONNECTED"
    print("PASS: RFID UID normalisation, card registry, migration, ingest by card, HTTP /api/users, USB bridge replies")
