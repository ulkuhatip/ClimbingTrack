"""Generate data/demo_plan.csv: SYNTHETIC training history with motion metrics for the capacity regressor.
Not human data. Every parameter below is an assumption chosen by us; see SENTETIK_VERI.md.
The older data/demo.csv (D00..D11, used by the success classifier) is not touched."""
from pathlib import Path
import datetime as dt
import numpy as np
import pandas as pd

SEED=7;USERS=40;SESSIONS=6;SETS=4
# exercise: median capacity, spread (log sd), fatigue per hard set, full range of motion (cm), seconds per rep
SPEC={"pushup":(16,.40,.10,14,1.9),"squat":(20,.35,.08,30,2.4),"plank":(60,.45,.12,None,None),"hang":(16,.40,.15,None,None)}
METRICS=["full_reps","half_reps","rejected_reps","rep_time_mean_s","rom_mean_cm","consistency","hold_breaks","hold_stability_cm"]
COLS=["user_id","session_id","set_index","exercise","target","actual","rest_before_s","source","recorded_at"]+METRICS

def generate(seed=SEED):
    rng=np.random.default_rng(seed);rows=[];start=dt.datetime(2026,2,1,8,tzinfo=dt.timezone.utc)
    for u in range(USERS):
        fitness=rng.normal(0,1)                              # shared by all exercises of one athlete
        technique=float(np.clip(rng.normal(.75,.13),.35,.98))# 1 = clean, even movement
        resist=float(np.clip(rng.normal(1,.3),.4,1.7))       # personal fatigue factor
        tau=float(rng.uniform(50,130))                       # recovery time constant (s)
        for ex,(med,sd,fat,rom,rep_s) in SPEC.items():
            rep=rom is not None
            cap=med*np.exp(sd*(.7*fitness+.7*rng.normal()))
            gain=rng.normal(.022,.025)                       # progress per session; some athletes stall or regress
            believed=cap*rng.uniform(.75,1.15)               # what the athlete thinks they can do
            for s in range(SESSIONS):
                day=cap*(1+gain)**s*np.exp(rng.normal(0,.06))# form of the day
                fatigue=0.0
                for k in range(1,SETS+1):
                    rest=int(rng.choice([45,60,90,120,150]))
                    fatigue*=np.exp(-rest/tau)
                    now=max(1.0,day*(1-min(.6,fatigue))*np.exp(rng.normal(0,.05)))
                    target=max(1 if rep else 3,round(believed*rng.uniform(.85,1.15)))
                    # The set is stopped at the target about half of the time, otherwise continued to the limit.
                    done=target if now>=target and rng.random()<.5 else now
                    effort=min(1.0,done/now)
                    m=dict.fromkeys(METRICS)
                    if rep:
                        full=int(done);halves=int(rng.poisson(max(0,(1.1-technique)*full*.25*effort**2)))
                        m.update(full_reps=full,half_reps=halves,rejected_reps=int(rng.poisson(.15)),
                                 rep_time_mean_s=round(rep_s*(1.25-.25*technique+.25*effort)*np.exp(rng.normal(0,.08)),2),
                                 rom_mean_cm=round(rom*(.72+.25*technique-.06*effort)+rng.normal(0,1.0),1),   # ~1 cm sensor noise
                                 consistency=round(float(np.clip(100*technique-12*effort+rng.normal(8,5),0,100)),1))
                        actual=float(full)
                    else:
                        actual=round(float(done),1)
                        m.update(hold_breaks=int(rng.poisson(max(0,(1.05-technique)*1.6*effort**2))),
                                 hold_stability_cm=round(float(max(.2,(1.3-technique)*2.2*effort+rng.normal(0,.25))),1))
                    if rng.random()<.03:m=dict.fromkeys(METRICS)    # record without sensor metrics (like a manual entry)
                    rows.append([f"P{u:02}",f"plan-{ex}-{s}",k,ex,target,actual,rest,"synthetic",
                                 (start+dt.timedelta(days=3*s,minutes=u*15+k*3)).isoformat()]+[m[c] for c in METRICS])
                    fatigue+=fat*resist*effort*2
                    believed=.6*believed+.4*(actual if actual<target else max(actual,target*1.03))
    return pd.DataFrame(rows,columns=COLS)

if __name__=="__main__":
    path=Path(__file__).resolve().parents[1]/"data"/"demo_plan.csv"
    d=generate();d.to_csv(path,index=False);print(f"{len(d)} SYNTHETIC rows -> {path}")
