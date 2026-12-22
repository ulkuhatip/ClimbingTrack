"""Performance capacity regressor: Random Forest Regressor, one model per exercise.

Question answered: "how many repetitions / seconds would this athlete probably reach in the NEXT set?"
Inputs come only from sets recorded BEFORE that set, plus the planned rest and set number. The result, the target and
the motion metrics of the set being predicted are never inputs.

Modes are trained separately and never mixed: demo = synthetic, real = sensor + manual. Desk tests (bench) are never
used for training. With too little real data no model is saved and predict() refuses (InsufficientData).
python ai/capacity_model.py train --mode demo
"""
from pathlib import Path
import argparse,json,sys
import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestRegressor
from sklearn.metrics import mean_absolute_error,mean_squared_error
from sklearn.model_selection import GroupKFold,GroupShuffleSplit

EXERCISES=("pushup","squat","plank","hang")
REP=("pushup","squat")
SOURCES={"demo":("synthetic",),"real":("sensor","manual")}
MIN_ROWS,MIN_USERS=60,6      # to train at all (per exercise)
MIN_HISTORY=5                # earlier sets one athlete needs before a personal estimate is given
COMMON=["prev_actual","mean_last3","best_last6","success_rate","rest_before_s","mean_rest_last3","set_index","trend"]
FEATURES={**{e:COMMON+["full_ratio","half_ratio","rom_cm","rep_time_s","consistency"] for e in REP},
          **{e:COMMON+["breaks","stability_cm"] for e in ("plank","hang")}}
LABELS={"prev_actual":"Önceki setin sonucu","mean_last3":"Son 3 set ortalaması","best_last6":"Son 6 setin en iyisi",
        "success_rate":"Hedef başarı oranı (son 6)","rest_before_s":"Planlanan dinlenme","mean_rest_last3":"Son 3 set dinlenme ort.",
        "set_index":"Set numarası","trend":"Gelişim trendi","full_ratio":"Tam tekrar oranı","half_ratio":"Yarım tekrar oranı",
        "rom_cm":"Hareket mesafesi","rep_time_s":"Tempo (tekrar süresi)","consistency":"Hareket tutarlılığı",
        "breaks":"Pozisyon kesintisi","stability_cm":"Pozisyon oynaması"}

class InsufficientData(ValueError):pass

def _metrics(v):
    if isinstance(v,dict):return v
    return json.loads(v) if isinstance(v,str) and v else {}

def _mean(values):
    v=[float(x) for x in values if isinstance(x,(int,float)) and not isinstance(x,bool)]
    return float(np.mean(v)) if v else np.nan

def history_features(past,exercise,rest,set_index):
    """past: earlier sets of ONE athlete and ONE exercise, oldest first (dicts with target, actual, rest_before_s, metrics)."""
    actual=[float(r["actual"]) for r in past];last3,last6=past[-3:],past[-6:]
    x={"prev_actual":actual[-1],"mean_last3":np.mean(actual[-3:]),"best_last6":max(actual[-6:]),
       "success_rate":np.mean([r["actual"]>=r["target"] for r in last6]),"rest_before_s":float(rest),
       "mean_rest_last3":np.mean([r["rest_before_s"] for r in last3]),"set_index":int(set_index),
       "trend":np.polyfit(np.arange(len(last6)),actual[-6:],1)[0] if len(last6)>=3 else 0.0}
    ms=[_metrics(r.get("metrics")) for r in last3]
    if exercise in REP:
        full=half=rejected=0
        for m in ms:full+=m.get("full_reps") or 0;half+=m.get("half_reps") or 0;rejected+=m.get("rejected_reps") or 0
        n=full+half+rejected
        x.update(full_ratio=full/n if n else np.nan,half_ratio=half/n if n else np.nan,rom_cm=_mean(m.get("rom_mean_cm") for m in ms),
                 rep_time_s=_mean(m.get("rep_time_mean_s") for m in ms),consistency=_mean(m.get("consistency") for m in ms))
    else:x.update(breaks=_mean(m.get("hold_breaks") for m in ms),stability_cm=_mean(m.get("hold_stability_cm") for m in ms))
    return {k:float(x[k]) for k in FEATURES[exercise]}

def _check_sources(rows,mode):
    if mode not in SOURCES:raise ValueError("Capacity model modes: demo or real")
    bad={r["source"] for r in rows}-set(SOURCES[mode])
    if bad:raise ValueError(f"Source mismatch for {mode}: {sorted(bad)}; real, bench and synthetic data are never mixed")

def load_rows(mode):
    """Rows for fit(). Demo: only the P.. athletes of demo_plan.csv; the D.. athletes of demo.csv have no motion metrics."""
    import db
    rows=db.rows(list(SOURCES[mode]),extra=True)
    return [r for r in rows if r["user_id"].startswith("P")] if mode=="demo" else rows

def training_rows(rows,exercise):
    """One row per set that has at least one earlier set. Returns X, y, user groups."""
    by={}
    for r in sorted((r for r in rows if r["exercise"]==exercise),key=lambda r:(r["recorded_at"],r["set_index"])):by.setdefault(r["user_id"],[]).append(r)
    X,y,g=[],[],[]
    for user,sets in by.items():
        for i in range(1,len(sets)):
            X.append(history_features(sets[max(0,i-6):i],exercise,sets[i]["rest_before_s"],sets[i]["set_index"]))
            y.append(float(sets[i]["actual"]));g.append(user)
    return pd.DataFrame(X,columns=FEATURES[exercise]),np.array(y),np.array(g)

# The forest learns the CHANGE relative to the athlete's own last-3 average (y / mean_last3), and history values are given
# relative to that average too. So an athlete outside the training range still gets an estimate on their own scale.
RELATIVE=("prev_actual","best_last6","trend")
def _inputs(X,med=None):
    Z=X.copy();base=Z["mean_last3"].clip(lower=1.0)
    for k in RELATIVE:Z[k]=Z[k]/base
    if med is None:med=Z.median().fillna(0.0)
    return Z.fillna(med),base.to_numpy(),med

def _errors(y,p):return {"mae":round(float(mean_absolute_error(y,p)),3),"rmse":round(float(np.sqrt(mean_squared_error(y,p))),3)}
def _forest():return RandomForestRegressor(n_estimators=200,max_depth=7,min_samples_leaf=5,random_state=42)
def _fit_eval(X,y,tr,te):
    Z,base,med=_inputs(X.iloc[tr])                            # imputation values from the training athletes only
    m=_forest().fit(Z,y[tr]/base)
    Zt,bt,_=_inputs(X.iloc[te],med)
    out={"random_forest":_errors(y[te],m.predict(Zt)*bt),
         "baseline_mean":_errors(y[te],np.full(len(te),y[tr].mean())),
         "baseline_previous":_errors(y[te],X["prev_actual"].iloc[te]),
         "baseline_last3":_errors(y[te],X["mean_last3"].iloc[te])}
    return m,med,out
BASELINES=("baseline_mean","baseline_previous","baseline_last3")

def fit(rows,mode,out):
    _check_sources(rows,mode)
    out=Path(out);out.mkdir(parents=True,exist_ok=True)
    report={"mode":mode,"split":"Kullanıcı bazlı: test sporcuları eğitimde yok","models":{},
            "warning":"Sentetik veri: gerçek sporcu performansı hakkında kanıt değildir." if mode=="demo" else "Keşifsel sonuç: küçük gerçek veri seti genelleme kanıtı değildir."}
    for ex in EXERCISES:
        path=out/f"capacity_{mode}_{ex}.joblib"
        X,y,g=training_rows(rows,ex);users=len(set(g))
        if len(y)<MIN_ROWS or users<MIN_USERS:
            path.unlink(missing_ok=True)                      # never keep a model that the current data does not justify
            report["models"][ex]={"status":"insufficient","rows":len(y),"users":users,"need_rows":MIN_ROWS,"need_users":MIN_USERS};continue
        tr,te=next(GroupShuffleSplit(n_splits=1,test_size=.3,random_state=42).split(X,y,g))
        model,med,res=_fit_eval(X,y,tr,te)
        folds=[_fit_eval(X,y,a,b)[2] for a,b in GroupKFold(5).split(X,y,g)]
        cv={k:{"mae_mean":round(float(np.mean([f[k]["mae"] for f in folds])),3),"mae_std":round(float(np.std([f[k]["mae"] for f in folds])),3)} for k in res}
        best=min(BASELINES,key=lambda k:res[k]["mae"]);cv_best=min(cv[k]["mae_mean"] for k in BASELINES)
        reliable=res["random_forest"]["mae"]<res[best]["mae"] and cv["random_forest"]["mae_mean"]<cv_best
        joblib.dump({"model":model,"median":med.to_dict(),"features":FEATURES[ex],"exercise":ex,"mode":mode,"beats_baseline":reliable},path)
        imp=sorted(zip(FEATURES[ex],model.feature_importances_),key=lambda t:-t[1])
        report["models"][ex]={"status":"trained","unit":"tekrar" if ex in REP else "sn","train_rows":len(tr),"test_rows":len(te),
            "train_users":len(set(g[tr])),"test_users":len(set(g[te])),**res,"cv5":cv,"best_baseline":best,"beats_baseline":reliable,
            "importance":[[k,round(float(v),3)] for k,v in imp]}
    (out/f"capacity_{mode}_metrics.json").write_text(json.dumps(report,indent=2,ensure_ascii=False),encoding="utf-8")
    return report

_cache={}
def _load(path):
    key=(str(path),path.stat().st_mtime_ns)
    if key not in _cache:_cache.clear() if len(_cache)>8 else None;_cache[key]=joblib.load(path)   # only files written by fit()
    return _cache[key]

def predict(rows,mode,out,exercise,candidates):
    """rows: the athlete's own earlier sets. candidates: [(rest_s,set_index),...] -> estimated capacity for each."""
    _check_sources(rows,mode)
    past=sorted((r for r in rows if r["exercise"]==exercise),key=lambda r:(r["recorded_at"],r["set_index"]))
    if len({r["user_id"] for r in past})>1:raise ValueError("History must belong to one athlete")
    if len(past)<MIN_HISTORY:raise InsufficientData(f"Kişisel tahmin için en az {MIN_HISTORY} geçmiş set gerekli (şu an {len(past)})")
    path=Path(out)/f"capacity_{mode}_{exercise}.joblib"
    if not path.exists():raise InsufficientData("Bu veri kaynağı için eğitilmiş kapasite modeli yok (veri yetersiz ya da eğitilmedi)")
    a=_load(path)
    if a["mode"]!=mode or a["exercise"]!=exercise:raise ValueError("Wrong model file")
    if not a["beats_baseline"]:raise InsufficientData("Kapasite modeli basit yöntemden iyi değil, bu yüzden kullanılmadı")
    X=pd.DataFrame([history_features(past[-6:],exercise,r,k) for r,k in candidates],columns=a["features"])
    F,base,_=_inputs(X,pd.Series(a["median"]));trees=np.array([t.predict(F.to_numpy())*base for t in a["model"].estimators_])
    return [{"capacity":round(float(c),2),"tree_p10":round(float(lo),2),"tree_p90":round(float(hi),2)}
            for c,lo,hi in zip(trees.mean(0),np.percentile(trees,10,0),np.percentile(trees,90,0))],X.iloc[0].to_dict()

if __name__=="__main__":
    sys.path.insert(0,str(Path(__file__).resolve().parents[1]));import db
    p=argparse.ArgumentParser();p.add_argument("cmd",choices=["train"]);p.add_argument("--mode",choices=["demo","real"],required=True)
    p.add_argument("--out",type=Path,default=Path(__file__).resolve().parents[1]/"artifacts");a=p.parse_args()
    db.init()
    if a.mode=="demo":db.import_demo_plan()
    print(json.dumps(fit(load_rows(a.mode),a.mode,a.out),indent=2,ensure_ascii=False))
