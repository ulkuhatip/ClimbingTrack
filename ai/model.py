"""Train and evaluate per-exercise next-set success prototypes.
Only previously recorded sets are features; actual for the current set is label only.
"""
from pathlib import Path
import argparse, json
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier
from sklearn.dummy import DummyClassifier
from sklearn.model_selection import GroupShuffleSplit
from sklearn.metrics import accuracy_score, f1_score, balanced_accuracy_score, brier_score_loss, confusion_matrix
import joblib

ROOT=Path(__file__).resolve().parents[1]
COLS=["user_id","session_id","set_index","exercise","target","actual","rest_before_s","source","recorded_at"]
FEATURES=["target","rest_before_s","set_index","previous_actual","mean_last3","success_last3"]
# Four exercises of the two-station system; pullup kept for records of the earlier single-station firmware.
EXERCISES={"pushup","squat","plank","hang","pullup"}
REP_EXERCISES={"pushup","squat","pullup"}   # target/actual = repetitions; others = seconds in position
SOURCES={"synthetic","sensor","manual","bench"}
# Training rules (shown on the Model Lab page). Same numbers as the checks in fit().
RF_PARAMS=dict(n_estimators=200,max_depth=5,min_samples_leaf=3,random_state=42)
MIN_ROWS,MIN_USERS,TEST_SIZE=20,4,.30
FEATURE_TEXT={"target":"aday hedef","rest_before_s":"setten önceki dinlenme (sn)","set_index":"seanstaki set sırası",
              "previous_actual":"bir önceki setin sonucu","mean_last3":"son 3 setin ortalaması","success_last3":"son 3 setteki başarı oranı"}
def validate(df):
    missing=set(COLS)-set(df.columns)
    if missing: raise ValueError(f"Missing columns: {missing}")
    df=df[COLS].copy()
    for c in ["target","actual","rest_before_s","set_index"]:
        df[c]=pd.to_numeric(df[c], errors="raise")
        if not np.isfinite(df[c]).all(): raise ValueError(f"Invalid {c}")
    if (df.target<=0).any() or (df.actual<0).any() or (df.rest_before_s<0).any() or (df["set_index"]<1).any(): raise ValueError("Invalid numeric range")
    if not set(df.exercise)<=EXERCISES or not set(df.source)<=SOURCES: raise ValueError("Invalid exercise/source")
    if df[["user_id","session_id"]].isna().any().any(): raise ValueError("Missing identity")
    df["recorded_at"]=pd.to_datetime(df.recorded_at,utc=True,errors="raise",format="mixed")
    if df.duplicated(["user_id","session_id","exercise","set_index"]).any(): raise ValueError("Duplicate set")
    return df.sort_values(["recorded_at","set_index"],kind="stable")
def feature_rows(df):
    rows=[]
    for (_,exercise), g in df.groupby(["user_id","exercise"], sort=False):
        past=[]
        for r in g.itertuples(index=False):
            if past:
                last=past[-3:]
                rows.append(dict(user_id=r.user_id,exercise=exercise, target=r.target,
                    rest_before_s=r.rest_before_s,set_index=r.set_index, previous_actual=last[-1][0],
                    mean_last3=float(np.mean([x[0] for x in last])),
                    success_last3=float(np.mean([x[1] for x in last])),
                    label=int(r.actual>=r.target)))
            past.append((r.actual,int(r.actual>=r.target)))
    return pd.DataFrame(rows)
def metrics(y,p):
    h=(p>=.5).astype(int)
    return {"accuracy":round(accuracy_score(y,h),3),"balanced_accuracy":round(balanced_accuracy_score(y,h),3),
            "f1":round(f1_score(y,h,zero_division=0),3),"brier":round(brier_score_loss(y,p),3),
            # [[TN, FP], [FN, TP]]; rows = true label (0 fail, 1 success), cols = predicted label.
            "confusion_matrix":confusion_matrix(y,h,labels=[0,1]).tolist()}
def readiness(df):
    """Per exercise: is there enough data to train? Uses the same rules as fit(); nothing is trained here."""
    out={}
    f=feature_rows(validate(df)) if len(df) else pd.DataFrame(columns=["exercise","user_id","label"])
    for ex in sorted(EXERCISES-{"pullup"}):
        g=f[f.exercise==ex] if len(f) else f
        rows,users,classes=int(len(g)),int(g.user_id.nunique()) if len(g) else 0,int(g.label.nunique()) if len(g) else 0
        missing=[]
        if rows<MIN_ROWS:missing.append(f"{MIN_ROWS-rows} more usable sets")
        if users<MIN_USERS:missing.append(f"{MIN_USERS-users} more athletes")
        if classes<2:missing.append("both outcomes (target reached / missed)")
        out[ex]={"usable_rows":rows,"users":users,"classes":classes,"ready":not missing,"missing":missing}
    return out
def model_path(out,mode,exercise):return Path(out)/f"{mode}_{exercise}.joblib"
def fit(df, mode, out):
    df=validate(df)
    allowed={"synthetic"} if mode=="demo" else {"sensor","manual"}
    if not set(df.source)<=allowed: raise ValueError(f"Source mismatch for {mode}: {set(df.source)}; do not mix real, bench and synthetic.")
    f=feature_rows(df)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    raw=df
    report={"mode":mode,"warning":"Synthetic demonstration only; not evidence of real performance." if mode=="demo" else "Exploratory estimates; small dataset does not establish generalization or calibrated probabilities.","models":{},
            "dataset":{"sets":int(len(raw)),"users":int(raw.user_id.nunique()),"sources":sorted(set(raw.source)),
                       "per_exercise":{k:int(v) for k,v in raw.exercise.value_counts().items()}},
            "params":{**RF_PARAMS,"features":FEATURES,"feature_text":FEATURE_TEXT,"split":f"GroupShuffleSplit by athlete, test {int(TEST_SIZE*100)}% (train and test athletes differ)",
                      "baseline":"DummyClassifier(strategy='prior')","threshold":0.5,
                      "minimum":f">={MIN_ROWS} usable sets, >={MIN_USERS} athletes, both outcome classes"}}
    # A model that is not (re)trained now must not answer: remove artifacts from an earlier run.
    for ex in EXERCISES:
        old=model_path(out,mode,ex)
        if old.exists():old.unlink()
    # Every exercise gets a status, also with no data at all (then nothing is trained and nothing can predict).
    for ex in sorted((EXERCISES-{"pullup"})|(set(f.exercise) if len(f) else set())):
        g=f[f.exercise==ex] if len(f) else pd.DataFrame(columns=["user_id","label"])
        if len(g)<MIN_ROWS or g.user_id.nunique()<MIN_USERS or g.label.nunique()<2:
            report["models"][ex]={"status":"insufficient data (need >=20 usable rows, >=4 users, both outcome classes; minimum for testing only)",
                                 "usable_rows":int(len(g)),"users":int(g.user_id.nunique()) if len(g) else 0}; continue
        X=g[FEATURES]; y=g.label
        split=None
        for tr,te in GroupShuffleSplit(n_splits=20,test_size=TEST_SIZE,random_state=42).split(X,y,g.user_id):
            if y.iloc[tr].nunique()==2 and y.iloc[te].nunique()==2:
                split=(tr,te);break
        if split is None:
            report["models"][ex]={"status":"could not create two-class user-disjoint split"};continue
        tr,te=split
        model=RandomForestClassifier(**RF_PARAMS)
        model.fit(X.iloc[tr],y.iloc[tr])
        dummy=DummyClassifier(strategy="prior").fit(X.iloc[tr],y.iloc[tr])
        p=model.predict_proba(X.iloc[te])[:,1]; p0=dummy.predict_proba(X.iloc[te])[:,1]
        # Save evaluated model; never claim full-data performance from this holdout.
        joblib.dump({"model":model,"mode":mode,"exercise":ex,"features":FEATURES},out/f"{mode}_{ex}.joblib")
        report["models"][ex]={"status":"trained","train_rows":len(tr),"test_rows":len(te),
            "train_users":int(g.user_id.iloc[tr].nunique()),"test_users":int(g.user_id.iloc[te].nunique()),
            "train_success_rate":round(float(y.iloc[tr].mean()),3),"test_success_rate":round(float(y.iloc[te].mean()),3),
            "feature_importances":{k:round(float(v),3) for k,v in zip(FEATURES,model.feature_importances_)},
            "random_forest":metrics(y.iloc[te],p),"baseline":metrics(y.iloc[te],p0)}
    (out/f"{mode}_metrics.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    return report
def predict(df,model_path,user,exercise,target,rest,set_index):
    df=validate(df)
    # Only load locally generated/trusted joblib artifacts.
    artifact=joblib.load(model_path)
    if artifact["exercise"]!=exercise: raise ValueError("Wrong exercise model")
    allowed={"synthetic"} if artifact["mode"]=="demo" else {"sensor","manual"}
    if not set(df.source)<=allowed: raise ValueError("Model/data source mismatch")
    past=df[(df.user_id==user)&(df.exercise==exercise)].tail(3)
    if past.empty: raise ValueError("No history for user")
    if target<=0 or rest<0 or set_index<1: raise ValueError("Invalid candidate")
    x=pd.DataFrame([[target,rest,set_index,past.actual.iloc[-1],past.actual.mean(),(past.actual>=past.target).mean()]],columns=FEATURES)
    score=_proba(artifact["model"],x)[0]
    return {"mode":artifact["mode"],"user":user,"exercise":exercise,"target":target,"rest_before_s":rest,"model_score":round(score,3),
            "inputs":{k:round(float(v),3) for k,v in x.iloc[0].items()},
            "feature_importances":{k:round(float(v),3) for k,v in zip(FEATURES,artifact["model"].feature_importances_)},"note":"Uncalibrated model estimate; not a safe-training prescription. Synthetic demo is not real evidence."}
def _proba(m,x):
    p=m.predict_proba(x)
    return [float(v) for v in (p[:,list(m.classes_).index(1)] if 1 in m.classes_ else [0.0]*len(x))]
def analyze(df,user,exercise,n=6):
    """Plain statistics of the user's recent history (no model)."""
    g=df[(df.user_id==user)&(df.exercise==exercise)]
    if g.empty:raise ValueError("No history for user")
    last=g.tail(n)
    slope=float(np.polyfit(np.arange(len(last)),last.actual.astype(float),1)[0]) if len(last)>=3 else None
    return {"sets":int(len(g)),"recent_sets":int(len(last)),"last_target":float(g.target.iloc[-1]),"last_actual":float(g.actual.iloc[-1]),
            "recent_success_rate":round(float((last.actual>=last.target).mean()),3),"recent_mean_actual":round(float(last.actual.mean()),2),
            "trend_per_set":round(slope,3) if slope is not None else None,"mean_rest_s":round(float(last.rest_before_s.mean()),1)}
def recommend(df,model_path,user,exercise,rest,set_index,min_target,max_target,max_step_pct,min_score):
    """Suggest the next target INSIDE user-defined limits.
    Candidates: [min_target,max_target] and at most max_step_pct % away from the last target. Each candidate is scored by
    the trained model (same features as predict). The highest candidate whose score >= min_score is suggested; if none
    reaches it, the lowest allowed candidate is shown with a warning. Not a training prescription."""
    df=validate(df)
    artifact=joblib.load(model_path)
    if artifact["exercise"]!=exercise: raise ValueError("Wrong exercise model")
    allowed={"synthetic"} if artifact["mode"]=="demo" else {"sensor","manual"}
    if not set(df.source)<=allowed: raise ValueError("Model/data source mismatch")
    if not (0<min_target<=max_target<=1000) or not (0<max_step_pct<=100) or not (0.3<=min_score<=0.95):raise ValueError("Invalid limits")
    if rest<0 or set_index<1:raise ValueError("Invalid candidate")
    info=analyze(df,user,exercise)
    base=info["last_target"]
    lo=max(min_target,base*(1-max_step_pct/100));hi=min(max_target,base*(1+max_step_pct/100))
    if lo>hi:  # last target is outside the limits: stay inside the user's limits
        lo,hi=(min_target,min_target) if base<min_target else (max_target,max_target)
    step=1.0 if exercise in REP_EXERCISES else (5.0 if hi-lo>=10 else 1.0)
    grid=[float(v) for v in np.arange(np.ceil(lo/step-1e-9)*step,hi+1e-9,step)]
    cands=sorted(set(grid) if exercise in REP_EXERCISES and grid else {round(lo,1),round(hi,1),*grid})
    cands=[c for c in cands if lo-1e-9<=c<=hi+1e-9 and c>0][:60]
    past=df[(df.user_id==user)&(df.exercise==exercise)].tail(3)
    X=pd.DataFrame([[c,rest,set_index,past.actual.iloc[-1],past.actual.mean(),(past.actual>=past.target).mean()] for c in cands],columns=FEATURES)
    scores=_proba(artifact["model"],X)
    ok=[(c,s) for c,s in zip(cands,scores) if s>=min_score]
    choice,score=(max(ok,key=lambda t:t[0]) if ok else (cands[0],scores[0]))
    return {"mode":artifact["mode"],"user":user,"exercise":exercise,"unit":"tekrar" if exercise in REP_EXERCISES else "sn",
            "limits":{"min_target":min_target,"max_target":max_target,"max_step_pct":max_step_pct,"min_score":min_score},
            "analysis":info,"inputs":{k:round(float(v),3) for k,v in X.iloc[0].items() if k!="target"},
            "feature_importances":{k:round(float(v),3) for k,v in zip(FEATURES,artifact["model"].feature_importances_)},
            "suggested_target":choice,"suggested_score":round(score,3),"meets_min_score":bool(ok),
            "candidates":[{"target":c,"score":round(s,3)} for c,s in zip(cands,scores)],
            "note":("Within your limits only. " if ok else "No candidate reached the minimum score: the lowest allowed target is shown. ")+
                   "Uncalibrated model score; not a safe-training prescription. "+("Synthetic demo model." if artifact["mode"]=="demo" else "Exploratory real-data model.")}
def main():
    p=argparse.ArgumentParser(); sub=p.add_subparsers(dest="cmd",required=True)
    t=sub.add_parser("train");t.add_argument("csv",type=Path);t.add_argument("--mode",choices=["demo","real"],required=True)
    t.add_argument("--out",type=Path,default=ROOT/"artifacts")
    q=sub.add_parser("predict");q.add_argument("csv",type=Path);q.add_argument("--mode",choices=["demo","real"],required=True);q.add_argument("--user",required=True);q.add_argument("--exercise",choices=sorted(EXERCISES),required=True);q.add_argument("--target",type=float,required=True);q.add_argument("--rest",type=float,required=True);q.add_argument("--set",type=int,default=1);q.add_argument("--out",type=Path,default=ROOT/"artifacts")
    a=p.parse_args();df=pd.read_csv(a.csv,dtype={"user_id":str,"session_id":str})
    print(json.dumps(fit(df,a.mode,a.out) if a.cmd=="train" else predict(df,a.out/f"{a.mode}_{a.exercise}.joblib",a.user,a.exercise,a.target,a.rest,a.set),indent=2))
if __name__=="__main__":main()
