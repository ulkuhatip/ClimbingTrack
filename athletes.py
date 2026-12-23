"""Readable athlete summaries for the dashboards: sessions, sets and progress per exercise.

Every session carries `origin`: 'ornek' (sample history of the local demo, source 'synthetic') or 'cihaz' (measured on the
device or typed by hand: bench / sensor / manual). The two are never merged into one statistic: summaries are computed
per origin and the charts mark each point with its origin."""
import json
import db

EXERCISES=("pushup","squat","plank","hang")
REP=("pushup","squat")
ORIGIN={"synthetic":"ornek","bench":"cihaz","sensor":"cihaz","manual":"cihaz"}
ALL_SOURCES=("synthetic","bench","sensor","manual")

def _metrics(r):
    m=r.get("metrics")
    return json.loads(m) if isinstance(m,str) and m else (m or {})

def _avg(v):
    v=[float(x) for x in v if isinstance(x,(int,float)) and not isinstance(x,bool)]
    return round(sum(v)/len(v),1) if v else None

def sessions(user):
    """Sessions of one athlete, oldest first: [{session_id, origin, date, station_id, exercises: {ex: {...}}}]."""
    rows=db.user_sets(user,list(ALL_SOURCES))
    out={}
    for r in rows:
        if r["exercise"] not in EXERCISES:continue
        key=(ORIGIN[r["source"]],r["session_id"])
        s=out.setdefault(key,{"session_id":r["session_id"],"origin":key[0],"date":r["recorded_at"],"station_id":r.get("station_id"),"exercises":{}})
        m=_metrics(r)
        e=s["exercises"].setdefault(r["exercise"],{"sets":[]})
        e["sets"].append({"set":len(e["sets"])+1,"target":r["target"],"actual":r["actual"],"rest_s":r["rest_before_s"],
                          "met":r["actual"]>=r["target"],"half_reps":m.get("half_reps"),"rep_time_s":m.get("rep_time_mean_s"),
                          "tempo_rpm":m.get("tempo_rpm"),"rom_cm":m.get("rom_mean_cm"),"consistency":m.get("consistency"),
                          "hold_breaks":m.get("hold_breaks")})
    for s in out.values():
        for ex,e in s["exercises"].items():
            a=[x["actual"] for x in e["sets"]]
            e.update(best=max(a),mean=round(sum(a)/len(a),1),target=e["sets"][0]["target"],total=round(sum(a),1),
                     met=sum(x["met"] for x in e["sets"]),n=len(a),
                     consistency=_avg(x["consistency"] for x in e["sets"]),rep_time_s=_avg(x["rep_time_s"] for x in e["sets"]),
                     rest_s=_avg(x["rest_s"] for x in e["sets"][1:]) or e["sets"][0]["rest_s"])
    info={}
    with db.connect() as c:
        for r in c.execute("SELECT session_id,started_at,ended_at FROM sessions WHERE user_id=?",(user,)):info[r["session_id"]]=dict(r)
    res=sorted(out.values(),key=lambda s:s["date"])
    for s in res:
        i=info.get(s["session_id"]) or {}
        s["started_at"]=i.get("started_at");s["ended_at"]=i.get("ended_at")
        if s["started_at"]:s["date"]=min(s["date"],s["started_at"])
    return res

def _progress(ss,ex):
    """First vs last session of one origin for one exercise."""
    pts=[s for s in ss if ex in s["exercises"]]
    if not pts:return None
    f,l=pts[0]["exercises"][ex],pts[-1]["exercises"][ex]
    return {"sessions":len(pts),"first_best":f["best"],"last_best":l["best"],"change":round(l["best"]-f["best"],1),
            "last_target":l["target"],"last_mean":l["mean"],"last_met":l["met"],"last_n":l["n"],
            "best_ever":max(p["exercises"][ex]["best"] for p in pts)}

def overview(user):
    user=db.check_user_id(user)
    ss=sessions(user)
    by={o:[s for s in ss if s["origin"]==o] for o in ("ornek","cihaz")}
    summary={o:{"sessions":len(v),"sets":sum(e["n"] for s in v for e in s["exercises"].values()),
                "last":v[-1]["date"] if v else None,
                "exercises":{ex:_progress(v,ex) for ex in EXERCISES}} for o,v in by.items()}
    series={ex:[{"session_id":s["session_id"],"origin":s["origin"],"date":s["date"],"best":s["exercises"][ex]["best"],
                 "mean":s["exercises"][ex]["mean"],"target":s["exercises"][ex]["target"],"met":s["exercises"][ex]["met"],
                 "n":s["exercises"][ex]["n"]} for s in ss if ex in s["exercises"]] for ex in EXERCISES}
    return {"user":user,"name":db.user_name(user),"summary":summary,"series":series,"sessions":list(reversed(ss))}

def athlete_cards():
    out=[]
    for a in db.athletes():
        ov=overview(a["user_id"])
        last=ov["sessions"][0] if ov["sessions"] else None
        out.append({**a,"sessions":len(ov["sessions"]),"device_sessions":ov["summary"]["cihaz"]["sessions"],
                    "last_date":last["date"] if last else None,"last_origin":last["origin"] if last else None})
    return out
