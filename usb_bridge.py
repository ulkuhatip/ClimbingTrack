"""USB serial bridge: ESP32 JSON lines -> SQLite (live state, samples, completed sets) and replies back.
Works with the two-station firmware (firmware/climbtrack_duo) and the earlier single-station firmware.
Wi-Fi uses the same handler (ingest.py) through app.py /api/ingest, so both transports store identically.

python usb_bridge.py --port COM3 --source bench      # desk simulation (cardboard / hand)
python usb_bridge.py --port COM3 --source sensor     # only for verified real athlete measurements
Type firmware commands (e.g. "S1 EX squat", "S2 START", HELP) and press Enter."""
import argparse,json,re,threading
import serial
import db,ingest
p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
p.add_argument("--port",required=True);p.add_argument("--source",choices=["bench","sensor"],default="bench")
p.add_argument("--quiet",action="store_true",help="do not echo live messages")
a=p.parse_args();db.init()
LEGACY=re.compile(r"distance=(-?[\d.]+) cm reps=(\d+) hang=([\d.]+) s (RUN|IDLE)(?: rest=([\d.]+))?")
with serial.Serial(a.port,115200,timeout=1) as con:
    db.live(status="CONNECTED")
    print("Type firmware commands then Enter (HELP). CTRL+C exits. Close Arduino Serial Monitor before this.")
    lock=threading.Lock()
    def send(line):
        with lock:con.write((line.strip()+"\n").encode())
    def sender():
        while con.is_open:
            try: line=input()
            except (EOFError,KeyboardInterrupt):return
            try: send(line)
            except (serial.SerialException,OSError):return
    threading.Thread(target=sender,daemon=True).start()
    try:
        while True:
            line=con.readline().decode(errors="replace").strip()
            if not line:continue
            # v1 firmware status line ("distance=... cm reps=... hang=... s RUN rest=...")
            m=LEGACY.fullmatch(line)
            if m:
                print(line)
                db.live(float(m[1]) if float(m[1])>=0 else None,int(m[2]),float(m[3]),m[4],float(m[5]) if m[5] else None);continue
            try:d=json.loads(line)
            except json.JSONDecodeError:print(line);continue
            if not isinstance(d,dict):continue
            if d.get("type")!="live" or not a.quiet:print(line)
            try:r=ingest.process(d,a.source,"usb")
            except (ValueError,KeyError,TypeError) as e:print("Rejected:",e);continue
            if d.get("type")=="set":
                if r["stored"] is False and r["note"].startswith("invalid"):print("Invalid measurement — not saved.")
                else:print("SQLite:",r["note"])
            elif d.get("type")=="rfid":print("RFID:",r["note"])
            elif d.get("type") in ("offer_ack","offer_reply","target_applied","offer_cancelled"):print("PLAN:",r["note"])
            elif d.get("type")=="event" and r["note"]:print("SESSION:",r["note"])   # login / logout -> AI proposal
            for c in r["commands"]:
                if c.startswith("PROG "):print("PROGRAM ->",c)
                send(c)
    except KeyboardInterrupt:pass
    finally:db.set_all_status("DISCONNECTED")
