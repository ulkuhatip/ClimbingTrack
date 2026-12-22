"""Capacity regressor and planner (no hardware): upgrade of an old database, source separation, no data leakage, athlete-based
split, refusal with too little real data, limits, approval, re-planning, demo plan with desk results."""
import contextlib,copy,json,random,shutil,sqlite3,sys,tempfile
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,planner
from ai import capacity_model as cm
def fails(f,*a,err=ValueError):
    try:f(*a)
    except err as e:return str(e)
    raise AssertionError(f"accepted: {f.__name__}{a}")
def done(user,ex,actual,source,target=None,station=1,n=[0]):
    n[0]+=1;r=dict(user_id=user,session_id=f"t{n[0]}",set_index=1,exercise=ex,target=target or max(1,actual),actual=actual,rest_before_s=60,station_id=station)
    db.insert(r,source);return planner.on_set(db.find_set(r,source))

with tempfile.TemporaryDirectory() as tmp:
    tmp=Path(tmp);planner.ART=art=tmp/"art"
    # ---- 1) old database: rows kept, backup written once ----
    db.DB=tmp/"old.sqlite";db.init();db.import_demo()
    with contextlib.closing(sqlite3.connect(db.DB)) as c,c:
        for t in ("approvals","target_changes","target_offers","program_items","programs","plan_limits","web_sessions","accounts"):c.execute(f"DROP TABLE {t}")
        before=c.execute("SELECT * FROM sets ORDER BY id").fetchall()
    db.init();db.init();backups=list(tmp.glob("old.yedek-*.sqlite"));assert len(backups)==1
    for path in (db.DB,backups[0]):
        with contextlib.closing(sqlite3.connect(path)) as c:assert c.execute("SELECT * FROM sets ORDER BY id").fetchall()==before,path
    # ---- 2) training: demo only from synthetic; sources never mixed ----
    db.DB=tmp/"p.sqlite";db.init();assert db.import_demo_plan()==3840 and db.import_demo_plan()==0
    rows=db.rows(["synthetic"],extra=True)
    fails(cm.fit,rows,"real",art);fails(cm.fit,rows+[{**rows[0],"source":"bench"}],"demo",art);fails(cm.fit,rows,"bench",art)
    rep=cm.fit(rows,"demo",art)
    for ex,m in rep["models"].items():
        assert m["status"]=="trained" and m["train_users"]==28 and m["test_users"]==12
        assert m["beats_baseline"] and m["random_forest"]["mae"]<min(m[b]["mae"] for b in cm.BASELINES) and m["random_forest"]["rmse"]>=m["random_forest"]["mae"],(ex,m)
    # ---- 3) no leakage: the row of a set does not change with that set's own result, target or metrics, nor with later sets ----
    one=[r for r in rows if r["user_id"]=="P03" and r["exercise"]=="squat"];X,y,_=cm.training_rows(one,"squat")
    srt=sorted(one,key=lambda r:(r["recorded_at"],r["set_index"]));k=10;ch=copy.deepcopy(srt)
    for r in ch[k:]:r.update(actual=999,target=1,metrics=json.dumps({"full_reps":999,"half_reps":50}))
    X2,y2,_=cm.training_rows(ch,"squat");assert X.iloc[k-1].equals(X2.iloc[k-1]) and y[k-1]!=y2[k-1] and not X.iloc[k].equals(X2.iloc[k])
    # ---- 4) real data: too little -> no model, no personal model estimate; a stale file is removed ----
    db.register_card("62685B51","U01","Bir")
    for a in (9,10,11,10,12,11):done("U01","pushup",a,"sensor")
    shutil.copy(art/"capacity_demo_pushup.joblib",art/"capacity_real_pushup.joblib")
    rr=cm.fit(db.rows(["sensor","manual"],extra=True),"real",art)
    assert all(m["status"]=="insufficient" for m in rr["models"].values()) and not list(art.glob("capacity_real_*.joblib"))
    c=planner.capacity("U01","pushup","real",[(90,1)]);assert c["basis"]=="rule" and "Model kullanılmadı" in c["note"]
    assert planner.capacity("U01","pushup","demo",[(90,1)])["basis"]=="none"                       # real history is invisible to demo mode
    assert planner.capacity("U01","pushup","bench",[(90,1)])["basis"]=="none"
    assert planner.capacity("P00","pushup","demo",[(90,1)])["basis"]=="model"
    assert planner.capacity("P00","pushup","real",[(90,1)])["basis"]=="none"
    # ---- 5) limits hold for many athletes and random limits; the step rule holds ----
    rnd=random.Random(5)
    for u in ("P00","P07","P13","P21","P39"):
        lim={}
        for ex,d in planner.DEFAULT_LIMITS.items():
            lo=rnd.randint(1,20);lim[ex]={**d,"min_target":lo,"max_target":lo+rnd.randint(0,30),"min_rest_s":60,"max_rest_s":60+15*rnd.randint(0,6)}
        p=planner.create_program(u,1,"demo",lim,"t");assert {i["exercise"] for i in p["items"]}==set(lim) and p["status"]=="proposed"
        for i in p["items"]:
            l=lim[i["exercise"]];assert l["min_target"]<=i["target"]<=l["max_target"] and l["min_rest_s"]<=i["rest_s"]<=l["max_rest_s"] and l["min_sets"]<=i["set_total"]<=l["max_sets"]
            last=planner.history(u,i["exercise"],"demo")[-1]["actual"];assert i["target"]<=max(l["min_target"],last*(1+l["max_step_pct"]/100))
    D=planner.DEFAULT_LIMITS["pushup"]
    for bad in ({"min_target":0},{"min_target":30},{"max_target":101},{"min_target":5.5},{"max_sets":9},{"max_rest_s":float("nan")},{"max_step_pct":0},{"min_sets":None},{"max_step_pct":80}):
        fails(planner.create_program,"U01",1,"bench",{"pushup":{**D,**bad}},"t")
    fails(planner.create_program,"U01",3,"bench",{"pushup":D},"t");fails(planner.create_program,"U01",1,"mixed",{"pushup":D},"t");fails(planner.create_program,"U01",1,"bench",{},"t")
    # ---- 6) approval and re-planning ----
    L={"pushup":{**D,"min_sets":3,"max_sets":3}}
    p=planner.create_program("U01",1,"real",L,"t");o=p["offers"][0]
    done("U01","pushup",10,"sensor");assert planner.get_program(p["id"])["items"][0]["status"]=="pending"       # not approved: set is not counted
    fails(planner.decide,o["id"],"accept","U02","web");planner.decide(o["id"],"accept","U01","web");planner.decide(o["id"],"accept","U01","web")
    fails(planner.decide,o["id"],"reject","U01","web")
    done("U01","pushup",20,"bench");done("U01","pushup",20,"sensor",station=2);done("U01","squat",20,"sensor")
    assert planner.get_program(p["id"])["items"][0]["status"]=="pending"                                        # desk test / other station / other exercise
    t0=planner.get_program(p["id"])["items"][0]["target"]
    note=done("U01","pushup",t0-2,"sensor");q=planner.get_program(p["id"]);ch=q["offers"][-1]
    assert "waits for approval" in note and ch["kind"]=="change" and ch["status"]=="pending" and q["items"][1]["target"]==t0   # unchanged until accepted
    assert all(D["min_target"]<=x["new_target"]<x["old_target"] and x["new_rest_s"]>=x["old_rest_s"] and x["new_target"]>=x["old_target"]*(1-D["max_step_pct"]/100)-1 for x in ch["changes"]) and len(ch["changes"])==2
    planner.decide(ch["id"],"reject","U01","web");q=planner.get_program(p["id"]);assert q["items"][1]["target"]==t0 and q["offers"][-1]["kind"]=="next"
    done("U01","pushup",t0-3,"sensor");q=planner.get_program(p["id"]);ch=q["offers"][-1];planner.decide(ch["id"],"accept","U01","web")
    q=planner.get_program(p["id"]);assert q["items"][2]["target"]==ch["changes"][0]["new_target"]<t0
    done("U01","pushup",30,"sensor");q=planner.get_program(p["id"]);assert q["status"]=="completed" and [i["status"] for i in q["items"]]==["missed","missed","met"]
    with db.connect() as c:assert [tuple(r) for r in c.execute("SELECT decision,via FROM approvals ORDER BY id")]==[("accept","web"),("reject","web"),("accept","web")]
    # ---- 7) rejected program never reaches the device; demo plan keeps desk results as bench ----
    p=planner.create_program("U01",1,"real",L,"t");planner.decide(p["offers"][0]["id"],"reject","U01","web")
    assert planner.get_program(p["id"])["status"]=="rejected" and planner.device_commands(1,"U01","ABCD")==[]
    p=planner.create_program("P07",1,"demo",{"pushup":{**L["pushup"],"min_target":2}},"t");planner.decide(p["offers"][0]["id"],"accept","P07","web")
    n=len(planner.history("P07","pushup","demo"));done("P07","pushup",1,"bench");q=planner.get_program(p["id"])
    assert q["items"][0]["result_source"]=="bench" and len(planner.history("P07","pushup","demo"))==n
print("PASS: database upgrade + backup, synthetic/real/bench separation, no leakage, athlete-based split, RF beats baselines (synthetic), refusal on little real data, limits, approval, re-planning")
