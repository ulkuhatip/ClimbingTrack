"""Save firmware JSON set records from a USB serial connection.
Bench and sensor records are intentionally separated; user must validate measurements.
"""
import argparse,csv,json,datetime,threading
from pathlib import Path
import serial
from model import COLS
p=argparse.ArgumentParser();p.add_argument("--port",required=True);p.add_argument("--baud",type=int,default=115200);p.add_argument("--source",choices=["bench","sensor"],default="bench");p.add_argument("--file",type=Path);a=p.parse_args()
path=a.file or Path(__file__).resolve().parents[1]/"data"/f"{'real' if a.source=='sensor' else 'bench'}.csv"
path.parent.mkdir(parents=True,exist_ok=True)
with serial.Serial(a.port,a.baud,timeout=1) as con, path.open("a",newline="",encoding="utf-8") as f:
    w=csv.DictWriter(f,fieldnames=COLS)
    if f.tell()==0:w.writeheader();f.flush()
    print("Listening. Enter firmware commands (e.g. HELP, START, STOP) and press Enter. CTRL+C exits. Close Arduino Serial Monitor first.")
    def send_commands():
        while con.is_open:
            try: line=input()
            except (EOFError,KeyboardInterrupt):return
            try: con.write((line.strip()+"\n").encode())
            except (serial.SerialException,OSError):return
    threading.Thread(target=send_commands,daemon=True).start()
    try:
        while True:
            raw=con.readline().decode(errors="replace").strip()
            if not raw:continue
            print(raw)
            try: d=json.loads(raw)
            except json.JSONDecodeError:continue
            if d.get("type")!="set":continue
            if not d.get("valid",False):
                print("Invalid sensor recording ignored.");continue
            row={k:d[k] for k in COLS if k not in {"source","recorded_at"}}
            row.update(source=a.source,recorded_at=datetime.datetime.now(datetime.timezone.utc).isoformat())
            w.writerow(row);f.flush();print("Saved",path)
    except KeyboardInterrupt:pass
