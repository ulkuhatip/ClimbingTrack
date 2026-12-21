"""Second ML model (optional): classify the MOVEMENT PATTERN of a recorded set from real sensor-derived metrics.

Data: only sets that came from the ultrasonic sensor (source bench or sensor) AND were labelled by a person on the
dashboard (replay panel). Synthetic data is never used here. bench and sensor are trained separately, never mixed.
Labels: duzgun (controlled, full range), yarim (partial range), hizli (rushed), duzensiz (irregular), kopmali (position
breaks, plank/hang). Features come from the firmware's per-set metrics (rep time, range, tempo, consistency, holds).

Honest limits: a single distance sensor cannot see joint angles or body form; the label describes the distance
signal pattern only. With few labelled sets the model is not trained (status explains why).
python ai/motion_model.py train --source bench
"""
from pathlib import Path
import argparse,json,sys
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.dummy import DummyClassifier
from sklearn.model_selection import GroupShuffleSplit,StratifiedShuffleSplit
from sklearn.metrics import accuracy_score,balanced_accuracy_score,f1_score,confusion_matrix
import joblib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import db

FEATURES=["is_rep","target","actual_ratio","half_ratio","rejected","rep_time_mean_s","rep_time_cv","down_up_ratio",
          "rom_mean_cm","rom_cv","tempo_rpm","consistency","hold_ratio","hold_longest_ratio","hold_breaks",
          "hold_stability_cm","invalid_ratio","set_duration_s"]
MIN_ROWS,MIN_PER_CLASS=12,3

def features(row):
    m=json.loads(row["metrics"]) if row.get("metrics") else {}
    g=lambda k:float(m[k]) if isinstance(m.get(k),(int,float)) else 0.0
    rep=row["exercise"] in db.REP_EXERCISES
    t=float(row["target"]) or 1.0
    full,half=g("full_reps"),g("half_reps")
    dur=max(g("set_duration_s"),1e-6)
    return {"is_rep":float(rep),"target":t,"actual_ratio":float(row["actual"])/t,
            "half_ratio":half/(full+half) if full+half else 0.0,"rejected":g("rejected_reps"),
            "rep_time_mean_s":g("rep_time_mean_s"),"rep_time_cv":g("rep_time_std_s")/g("rep_time_mean_s") if g("rep_time_mean_s") else 0.0,
            "down_up_ratio":g("down_time_mean_s")/g("up_time_mean_s") if g("up_time_mean_s") else 0.0,
            "rom_mean_cm":g("rom_mean_cm"),"rom_cv":g("rom_std_cm")/g("rom_mean_cm") if g("rom_mean_cm") else 0.0,
            "tempo_rpm":g("tempo_rpm"),"consistency":g("consistency"),
            "hold_ratio":g("hold_total_s")/dur,"hold_longest_ratio":g("hold_longest_s")/t,"hold_breaks":g("hold_breaks"),
            "hold_stability_cm":g("hold_stability_cm"),"invalid_ratio":g("invalid_ratio"),"set_duration_s":dur}

def label_counts(source):
    return pd.Series([r["label"] for r in db.labelled_sets(source)],dtype=object).value_counts().to_dict()

def fit(source,out):
    if source not in ("bench","sensor"):raise ValueError("Motion model uses only bench or sensor records (never synthetic)")
    rows=[r for r in db.labelled_sets(source) if r.get("metrics")]
    report={"source":source,"status":"","labelled":len(rows),"counts":pd.Series([r["label"] for r in rows],dtype=object).value_counts().to_dict(),
            "note":"Distance-signal pattern only; not joint angles or body form."+(" bench = desk simulation, not athlete data." if source=="bench" else "")}
    out.mkdir(parents=True,exist_ok=True)
    def done(status,**k):
        report.update(status=status,**k);(out/f"motion_{source}_metrics.json").write_text(json.dumps(report,indent=2),encoding="utf-8");return report
    if len(rows)<MIN_ROWS:return done(f"insufficient data: {len(rows)} labelled sets, need >= {MIN_ROWS}")
    X=pd.DataFrame([features(r) for r in rows],columns=FEATURES);y=pd.Series([r["label"] for r in rows]);groups=pd.Series([r["user_id"] for r in rows])
    keep=y.map(y.value_counts())>=MIN_PER_CLASS
    X,y,groups=X[keep.values],y[keep.values],groups[keep.values]
    if y.nunique()<2:return done(f"insufficient data: need >= 2 labels with >= {MIN_PER_CLASS} sets each")
    split=None;how=""
    if groups.nunique()>=3:   # different people in train and test when possible
        for tr,te in GroupShuffleSplit(n_splits=30,test_size=.3,random_state=1).split(X,y,groups):
            if set(y.iloc[te])<=set(y.iloc[tr]) and y.iloc[tr].nunique()>=2:split=(tr,te);how="user-disjoint";break
    if split is None:
        tr,te=next(StratifiedShuffleSplit(n_splits=1,test_size=.3,random_state=1).split(X,y));split=(tr,te);how="stratified (same users in train/test: optimistic)"
    tr,te=split
    rf=RandomForestClassifier(n_estimators=200,max_depth=5,min_samples_leaf=2,random_state=1,class_weight="balanced").fit(X.iloc[tr],y.iloc[tr])
    dm=DummyClassifier(strategy="most_frequent").fit(X.iloc[tr],y.iloc[tr])
    labels=sorted(y.unique())
    def met(p):return {"accuracy":round(accuracy_score(y.iloc[te],p),3),"balanced_accuracy":round(balanced_accuracy_score(y.iloc[te],p),3),
                       "f1_macro":round(f1_score(y.iloc[te],p,average="macro",zero_division=0),3),"confusion_matrix":confusion_matrix(y.iloc[te],p,labels=labels).tolist()}
    joblib.dump({"model":rf,"source":source,"features":FEATURES,"labels":labels},out/f"motion_{source}.joblib")
    imp=sorted(zip(FEATURES,rf.feature_importances_),key=lambda t:-t[1])[:6]
    return done("trained",split=how,labels=labels,train_rows=len(tr),test_rows=len(te),random_forest=met(rf.predict(X.iloc[te])),
                baseline=met(dm.predict(X.iloc[te])),top_features=[[k,round(float(v),3)] for k,v in imp])

if __name__=="__main__":
    p=argparse.ArgumentParser();p.add_argument("cmd",choices=["train"]);p.add_argument("--source",choices=["bench","sensor"],required=True)
    p.add_argument("--out",type=Path,default=Path(__file__).resolve().parents[1]/"artifacts")
    a=p.parse_args();db.init();print(json.dumps(fit(a.source,a.out),indent=2,ensure_ascii=False))
