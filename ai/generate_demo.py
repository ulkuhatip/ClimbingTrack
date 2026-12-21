"""Generate SYNTHETIC records for software tests and the class demo only, not human performance evidence.
Four exercises of the two-station system: pushup/squat (repetitions), plank/hang (seconds in position).
Patterns: per-user base level, per-session progress, within-session fatigue, rest effect, random noise."""
from pathlib import Path
import datetime as dt
import numpy as np
import pandas as pd
from model import COLS
rng=np.random.default_rng(42)
# exercise: (base range, noise sd, fatigue per set, progress per session, rest effect per 10 s, rounding)
SPEC={"pushup":((6,28),2.0,1.2,0.5,0.25,0),"squat":((10,35),2.4,1.0,0.6,0.20,0),
      "plank":((25,110),9.0,6.0,2.5,1.2,1),"hang":((5,30),2.5,1.8,0.6,0.35,1)}
rows=[]; start=dt.datetime(2026,1,1,tzinfo=dt.timezone.utc)
for u in range(12):
    for e,(rngb,sd,fat,prog,resteff,dec) in SPEC.items():
        base=float(rng.uniform(*rngb))
        for s in range(6):
            for k in range(1,5):
                rest=int(rng.choice([45,60,90,120,150]))
                target=max(1,round(base+rng.normal(0,sd*0.9)))
                actual=max(0,base+prog*s-fat*(k-1)+resteff*(rest-90)/10+rng.normal(0,sd))
                actual=round(actual) if dec==0 else round(actual,1)
                rows.append([f"D{u:02}",f"{e}-{s}",k,e,target,actual,rest,"synthetic",(start+dt.timedelta(days=s,minutes=u*20+k*3)).isoformat()])
path=Path(__file__).resolve().parents[1]/"data"/"demo.csv"
pd.DataFrame(rows,columns=COLS).to_csv(path,index=False)
print(f"{len(rows)} SYNTHETIC rows -> {path}")
