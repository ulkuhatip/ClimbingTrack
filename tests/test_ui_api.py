"""Checks for the four-page dashboard and its API (no hardware):
- untrained models never produce a result (predict/recommend refused, stale model files removed on retraining)
- real data shortage is reported per exercise; synthetic and real data stay separate
- /api/dataset (Model Lab), /api/coach (AI Coach), data-flow rate on /api/live
- the page has the coach and athlete sections; no Model Lab, no browser demo, no technical data-source wording
"""
import json,re,sys,tempfile,threading,urllib.request,urllib.error
from pathlib import Path
from http.server import ThreadingHTTPServer
ROOT=Path(__file__).resolve().parents[1];sys.path.insert(0,str(ROOT))
import db,app,ingest

with tempfile.TemporaryDirectory() as tmp:
    db.DB=Path(tmp)/"ui.sqlite";app.ART=Path(tmp)/"artifacts";db.init();db.import_demo()
    server=ThreadingHTTPServer(("127.0.0.1",0),app.Handler);threading.Thread(target=server.serve_forever,daemon=True).start()
    base=f"http://127.0.0.1:{server.server_port}"
    def get(p):return json.loads(urllib.request.urlopen(base+p).read())
    def post(p,d):
        r=urllib.request.Request(base+p,data=json.dumps(d).encode(),headers={"Content-Type":"application/json"},method="POST")
        return json.loads(urllib.request.urlopen(r).read())
    def refused(p,d,needle):
        try:post(p,d)
        except urllib.error.HTTPError as e:
            msg=json.loads(e.read())["error"];assert e.code==400 and needle in msg,(e.code,msg);return
        raise AssertionError("result produced without a trained model: "+p)
    pred=dict(mode="demo",user="D00",exercise="pushup",target=20,rest=90,set_index=2)
    rec=dict(mode="demo",user="D00",exercise="pushup",rest=90,set_index=2,min_target=10,max_target=30,max_step_pct=20,min_score=.6)

    # 1) nothing trained yet -> no result
    refused("/api/predict",pred,"Model not trained");refused("/api/recommend",rec,"Model not trained")
    c=get("/api/coach?mode=demo&user=D00&exercise=pushup")
    assert c["model"]["trained"] is False and c["analysis"]["sets"]==24 and c["data_note"]=="synthetic" and len(c["recent"])==12
    assert c["recent"]==sorted(c["recent"],key=lambda r:r["recorded_at"])          # chronological

    # 2) demo training -> results with explanation data
    rep=post("/api/train",{"mode":"demo"})
    assert rep["params"]["n_estimators"]==200 and rep["params"]["features"]==app.model.FEATURES
    assert rep["dataset"]["sources"]==["synthetic"] and rep["dataset"]["sets"]==1152
    for ex,m in rep["models"].items():
        assert m["status"]=="trained" and abs(sum(m["feature_importances"].values())-1)<.01,ex
    p=post("/api/predict",pred);assert 0<=p["model_score"]<=1 and set(p["inputs"])==set(app.model.FEATURES)
    r=post("/api/recommend",rec);assert "inputs" in r and set(r["feature_importances"])==set(app.model.FEATURES)
    assert get("/api/coach?mode=demo&user=D00&exercise=pushup")["model"]["trained"] is True

    # 3) real data: none -> every exercise insufficient, real model refuses, synthetic never counted as real
    ds=get("/api/dataset")
    assert ds["real_sets"]==0 and not any(v["ready"] for v in ds["real_readiness"].values())
    assert ds["sources"]["synthetic"]["sets"]==1152 and "sensor" not in ds["sources"]
    assert ds["groups"]["not_for_training"]==["bench"]
    rr=post("/api/train",{"mode":"real"})
    assert all(v["status"].startswith("insufficient") for v in rr["models"].values()) and set(rr["models"])=={"pushup","squat","plank","hang"}
    db.register_card("62685B51","U01","User 1")
    for i in range(3):db.insert({"user_id":"U01","session_id":"r1","set_index":i+1,"exercise":"pushup","target":10,"actual":9+i,"rest_before_s":60},"sensor")
    refused("/api/predict",{**pred,"mode":"real","user":"U01"},"Model not trained")
    c=get("/api/coach?mode=real&user=U01&exercise=pushup")
    assert c["data_note"]=="insufficient" and c["readiness"]["usable_rows"]==2 and c["readiness"]["users"]==1 and c["analysis"]["sets"]==3
    assert get("/api/coach?mode=demo&user=U01&exercise=pushup")["analysis"] is None   # real athlete not in synthetic data
    # bench records never enter the real model data
    db.insert({"user_id":"U01","session_id":"b1","set_index":1,"exercise":"pushup","target":10,"actual":10,"rest_before_s":60},"bench")
    assert get("/api/dataset")["real_sets"]==3

    # 4) a stale model file from an earlier run must not answer after a retrain without enough data
    stale=app.model.model_path(app.ART,"real","squat");stale.write_bytes((app.ART/"demo_squat.joblib").read_bytes())
    assert get("/api/coach?mode=real&user=U01&exercise=squat")["model"]["trained"] is True
    post("/api/train",{"mode":"real"});assert not stale.exists()
    refused("/api/predict",{**pred,"mode":"real","user":"U01","exercise":"squat"},"Model not trained")

    # 5) live data-flow indicator: measurements per second per station
    live={"type":"live","station_id":2,"seq":1,"ms":1000,"boot":"AB12","user_id":"U01","exercise":"plank","session_id":"S2-AB12-01","set_index":1,
          "state":"RUN","armed":True,"distance":30.0,"sensor_ok":True,"cal":[12,45],"samples":[[920+80*k,30.0] for k in range(5)]}
    ingest.process(live,"bench","wifi")
    st=get("/api/live")["stations"]
    assert st[1]["connected"] and st[1]["channel"]=="wifi" and st[1]["rate_hz"]==1.0 and st[0]["rate_hz"]==0.0,st

    # 6) page structure and demo isolation
    html=urllib.request.urlopen(base+"/").read().decode()
    # coach: Canlı Antrenman / Sporcular / Antrenman Programları; athlete: Programım / Geçmişim / Gelişimim
    for pid in ("page-live","page-athletes","page-programs","page-program","page-history","page-progress","links","stationTpl"):assert f'id="{pid}"' in html,pid
    assert "gerçek 3D iskelet takibi değil" in html
    # research tools are no longer in the main UI (the model code and its API stay, see test_app/test_planner)
    for gone in ("page-lab","page-coach","demoToggle","Model Lab","Sentetik","sentetik","bench","Veri kaynağı"):assert gone not in html,gone
    for gone in ("/static/demo.js","/static/plans.js"):
        try:urllib.request.urlopen(base+gone);raise AssertionError(gone+" still served")
        except urllib.error.HTTPError as e:assert e.code==404
    dash=urllib.request.urlopen(base+"/static/dashboard.js").read().decode()
    assert "TEMP-AUTOTEST" not in dash
    for gone in ("Sentetik","sentetik","synthetic","Model Lab","demo.js","/api/predict","/api/metrics"):assert gone not in dash,gone
    server.shutdown();server.server_close()
print("PASS: untrained models give no result, stale models removed, real-data shortage reported, sources separate, dataset/coach API, live data rate, coach/athlete pages without Model Lab or browser demo")
