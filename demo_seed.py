"""Local demo setup, run once by `python app.py --demo` (or `python demo_seed.py`).

- Three login accounts for the LOCAL demo: User 1 (U01), User 2 (U02), Coach (coach). Password: 123.
  The password 123 is a classroom convenience, not a security setting: app.py refuses it from other devices (--lan).
- Keeps the team's RFID cards: 62685B51 -> U01, E0544558 -> U02 (same as firmware config.h KNOWN_CARDS).
- Sample training history for U01 and U02 (push-up, squat, plank, hangboard; sets, reps/holds, rest, tempo, range of
  motion, consistency, breaks) so the athlete pages are not empty on the first start. Stored with source 'synthetic'
  and session IDs ORN-..., so it never mixes with device measurements (bench/sensor/manual) and never trains a model
  (the demo models use only the D../P.. synthetic athletes).
- A starting program for each athlete, derived from the sample history, so the device has targets at the first scan.

Runs only once per database (meta key 'demo_seed'). A restart adds nothing and deletes nothing."""
import datetime,random
import db,planner

DEMO_PASSWORD="123"
SEED_KEY="demo_seed"
ATHLETES=(("U01","User 1","62685B51",1),("U02","User 2","E0544558",2))
# Profiles (start -> end ability over the sample weeks): U01 intermediate and improving fast, U02 beginner, slower with misses.
PROFILES={
 "U01":{"seed":11,"pushup":(12,17),"squat":(15,21),"plank":(40,60),"hang":(12,20),"rest":{"pushup":75,"squat":75,"plank":60,"hang":120},
        "consistency":(78,92),"half":(0,1),"tempo":(2.0,1.7)},
 "U02":{"seed":22,"pushup":(5,8),"squat":(8,12),"plank":(20,32),"hang":(5,9),"rest":{"pushup":90,"squat":90,"plank":75,"hang":120},
        "consistency":(58,74),"half":(0,3),"tempo":(2.5,2.2)},
}
SESSIONS=8            # sample sessions per athlete, every 3-4 days, ending two days before the first start
FATIGUE={"pushup":.08,"squat":.07,"plank":.10,"hang":.12}
ROM={"pushup":13.5,"squat":27.0}

def _lerp(a,b,f):return a+(b-a)*f

def sample_sets(user,now):
    """Deterministic sample history of one athlete: list of set dicts for db.normalize (source 'synthetic')."""
    prof=PROFILES[user];rnd=random.Random(prof["seed"]);station=1 if user=="U01" else 2;out=[]
    first=(now-datetime.timedelta(days=2+3.5*(SESSIONS-1))).replace(hour=17,minute=30,second=0,microsecond=0)
    target={}
    for k in range(SESSIONS):
        f=k/(SESSIONS-1);day=first+datetime.timedelta(days=round(3.5*k));sid=f"ORN-{user}-{k+1:02d}";t=day;set_index=0
        for ex in planner.EXERCISES:
            rep=ex in planner.REP;lo,hi=prof[ex];ability=_lerp(lo,hi,f)+rnd.uniform(-.6,.6)*(1 if rep else 3)
            if ex not in target:target[ex]=float(int(lo*.9)) if rep else float(max(5,5*round(lo*.9/5)))
            rest=prof["rest"][ex];results=[]
            for n in range(1,4):
                set_index+=1
                a=ability*(1-FATIGUE[ex]*(n-1))+rnd.uniform(-1,1)*(.8 if rep else 2.5)
                a=max(1.0,round(a) if rep else round(a,1))
                rb=float(rest if n==1 else rest+rnd.randint(-10,15))
                m={"set_duration_s":0.0}
                if rep:
                    rt=round(_lerp(*prof["tempo"],f)+rnd.uniform(-.15,.15),2);half=rnd.randint(*prof["half"])
                    m.update(full_reps=int(a),half_reps=half,rejected_reps=rnd.randint(0,1),rep_time_mean_s=rt,tempo_rpm=round(60/rt,1),
                             rom_mean_cm=round(ROM[ex]*(1+rnd.uniform(-.08,.05)),1),consistency=round(_lerp(*prof["consistency"],f)+rnd.uniform(-5,5)),
                             set_duration_s=round(a*rt+2,1))
                else:
                    br=rnd.choice((0,0,1)) if user=="U01" else rnd.choice((0,1,1,2))
                    m.update(hold_longest_s=a,hold_total_s=round(a+br*rnd.uniform(1,3),1),hold_breaks=br,
                             hold_stability_cm=round(rnd.uniform(1.0,2.5) if user=="U01" else rnd.uniform(1.8,3.8),1),set_duration_s=round(a+br*2+3,1))
                t=t+datetime.timedelta(seconds=rb+m["set_duration_s"])
                out.append({"user_id":user,"session_id":sid,"set_index":set_index,"exercise":ex,"target":target[ex],"actual":a,
                            "rest_before_s":rb,"rest_measured":0 if n==1 else 1,"station_id":station,"metrics":m,
                            "recorded_at":t.astimezone(datetime.timezone.utc).isoformat()})
                results.append(a)
            # the sample coach raises the target after a session where every set reached it (same idea as the planner)
            if all(x>=target[ex] for x in results):target[ex]+=1 if rep else 5
            elif sum(x>=target[ex] for x in results)<2:target[ex]=max(1.0,target[ex]-(1 if rep else 5))
    return out

def _insert_sample(rows):
    cols=db.COLS+db.EXTRA;n=0
    with db.connect() as c:
        for r in rows:
            x=db.normalize(r,"synthetic")
            c.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)",(x["user_id"],))
            c.execute("INSERT OR IGNORE INTO sessions(user_id,session_id,station_id,started_at,ended_at,source) VALUES(?,?,?,?,?,?)",
                      (x["user_id"],x["session_id"],x["station_id"],x["recorded_at"],x["recorded_at"],"synthetic"))
            n+=c.execute(f"INSERT OR IGNORE INTO sets ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",[x[k] for k in cols]).rowcount
    return n

def _has_sample(user):
    with db.connect() as c:
        return c.execute("SELECT 1 FROM sets WHERE user_id=? AND source='synthetic' AND session_id LIKE 'ORN-%' LIMIT 1",(user,)).fetchone() is not None

def seed(now=None,log=print):
    """Idempotent: does the work only the first time on this database. Returns a short report."""
    db.init()
    if db.meta_get(SEED_KEY):return {"seeded":False}
    now=now or datetime.datetime.now().astimezone();rep={"seeded":True,"sample_sets":0,"programs":[]}
    db.set_account("coach",password=DEMO_PASSWORD,role="coach",name="Coach")
    for user,name,uid,_ in ATHLETES:
        owner=db.user_by_uid(uid)
        if owner is None:db.register_card(uid,user,name)
        elif owner["user_id"]!=user:log(f"Kart {uid} zaten {owner['user_id']} kullanıcısına kayıtlı: değiştirilmedi.")
        db.set_account(user,password=DEMO_PASSWORD,role="athlete",name=None if db.user_name(user) else name)
        if not _has_sample(user):rep["sample_sets"]+=_insert_sample(sample_sets(user,now))
        if planner.active_coach_program(user) is None:
            last=planner.latest_session(user,planner.SAMPLE_SOURCES)
            p=planner.propose_next(user,last,"ornek-kurulum",planner.SAMPLE_SOURCES)
            if p:planner.approve(p["id"],p["prescription"],"ornek-kurulum");rep["programs"].append(p["id"])
    db.meta_set(SEED_KEY,now.isoformat())
    return rep

if __name__=="__main__":
    r=seed()
    print(r if r["seeded"] else "Örnek veriler bu veri tabanına daha önce eklenmiş: hiçbir şey değişmedi.")
