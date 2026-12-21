"""PANEL TEST FEED (no hardware): writes a fake two-station live stream into a SEPARATE database file so the
dashboard (3D figures, sparklines, replay) can be checked. Never point it at data/climbtrack.sqlite.
  set CLIMBTRACK_DB=data/panel_test.sqlite   (PowerShell: $env:CLIMBTRACK_DB="data/panel_test.sqlite")
  python tests/panel_feed_sim.py      (in another terminal: python app.py, same CLIMBTRACK_DB)
Station 1: push-up wave 34 -> 17 cm. Station 2: plank inside the 12-45 cm band with short breaks.
Records are labelled 'bench' in that test file only; they are simulated, not measurements."""
import math,os,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db,ingest
if not os.environ.get("CLIMBTRACK_DB") or Path(os.environ["CLIMBTRACK_DB"]).resolve()==(Path(db.ROOT)/"data"/"climbtrack.sqlite").resolve():
    raise SystemExit("Set CLIMBTRACK_DB to a separate test file (e.g. data/panel_test.sqlite) first.")
db.init()
for uid,u,n in (("62685B51","U01","User 1"),("E0544558","U02","User 2")):
    if db.user_by_uid(uid) is None:db.register_card(uid,u,n)
BOOT="5EED";t0=time.time();seq=0
def dist(st,ms):
    t=ms/1000
    if st==1:return 25.5+8.5*math.cos(2*math.pi*t/2.2)              # 34 .. 17 cm, 2.2 s per rep
    return 80.0 if (t%14)>11.5 else 30+1.5*math.sin(t*1.3)            # plank, break every 14 s
def live(st,ms,state,set_index,samples,reps=0,hold=0.0):
    global seq;seq+=1
    ex="pushup" if st==1 else "plank";cal=[32,18] if st==1 else [12,45]
    return {"type":"live","station_id":st,"seq":seq,"ms":ms,"boot":BOOT,"user_id":"U0%d"%st,"rfid_uid":"","name":"User %d"%st,"exercise":ex,
            "session_id":f"S{st}-{BOOT}-01","set_index":set_index,"state":state,"armed":True,"repetition_count":reps,"half_reps":0,"target":10 if st==1 else 30,
            "elapsed_time":ms/1000 if state=="RUN" else None,"rest_time":None,"rest_plan":60,"hold_time":hold if st==2 else None,"hold_longest":hold,"in_position":st==2 and samples[-1][1]<45,
            "distance":samples[-1][1],"sensor_ok":True,"cal":cal,"samples":samples}
duration=float(sys.argv[1]) if len(sys.argv)>1 else 1e9
ms=0;last=0
while time.time()-t0<duration:
    ms=int((time.time()-t0)*1000)
    if ms-last>=200:
        for st in (1,2):
            smp=[[m,round(dist(st,m),1)] for m in range(last-last%80+80,ms+1,80)] or [[ms,round(dist(st,ms),1)]]
            reps=int(ms/2200)
            ingest.process(live(st,ms,"RUN",1,smp,reps,round((ms/1000)%14,1)),"bench","usb")
        last=ms
    if ms>12000 and not db.station_sets("bench"):
        for st in (1,2):
            ingest.process({"type":"set","station_id":st,"user_id":"U0%d"%st,"session_id":f"S{st}-{BOOT}-01","set_index":1,"exercise":"pushup" if st==1 else "plank",
                "target":10 if st==1 else 30,"actual":int(ms/2200) if st==1 else 11.5,"rest_before_s":60,"rest_measured":False,"valid":True,
                "metrics":{"full_reps":int(ms/2200),"half_reps":0,"rep_time_mean_s":2.2,"tempo_rpm":27.3,"rom_mean_cm":14,"consistency":96,"set_duration_s":ms/1000,"invalid_ratio":0},"cal":[32,18] if st==1 else [12,45]},"bench","usb")
    time.sleep(0.05)
