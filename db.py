"""Local SQLite store for the class prototype. Synthetic and bench records remain identifiable.
Two-station version: every set, live state row and sensor sample carries station_id, so the records of the two
stations never mix. Live measurements (live_state, samples) and completed sets (sets) are separate tables."""
import sqlite3,csv,datetime,hashlib,hmac,math,re,json,secrets
from pathlib import Path
ROOT=Path(__file__).resolve().parent
import os
# CLIMBTRACK_DB: optional other database file (e.g. a separate file for a panel test feed)
DB=Path(os.environ["CLIMBTRACK_DB"]) if os.environ.get("CLIMBTRACK_DB") else ROOT/"data"/"climbtrack.sqlite"
COLS=["user_id","session_id","set_index","exercise","target","actual","rest_before_s","source","recorded_at"]
# rest_measured: 1 = rest_before_s measured by the firmware (previous STOP -> this START),
# 0 = planned value typed/selected (first set of a session), NULL = not reported (synthetic, CSV, old firmware).
# Kept outside COLS so model features and CSV exports keep the agreed schema.
EXTRA=["rest_measured","station_id","metrics"]
# pullup: kept for records made with the earlier single-station firmware.
EXERCISES=("pushup","squat","plank","hang","pullup")
REP_EXERCISES=("pushup","squat","pullup")
SOURCES=("synthetic","bench","sensor","manual")
STATIONS=(1,2)
LABELS=("duzgun","yarim","hizli","duzensiz","kopmali")   # motion-pattern labels (second ML model)
SCHEMA="""
CREATE TABLE IF NOT EXISTS users (
  user_id TEXT PRIMARY KEY,
  name TEXT,
  rfid_uid TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  user_id TEXT NOT NULL REFERENCES users(user_id),
  session_id TEXT NOT NULL,
  PRIMARY KEY (user_id,session_id)
);
CREATE TABLE IF NOT EXISTS sets (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT NOT NULL, session_id TEXT NOT NULL, set_index INTEGER NOT NULL CHECK(set_index>0),
  exercise TEXT NOT NULL CHECK(exercise IN ('pushup','squat','plank','hang','pullup')),
  target REAL NOT NULL CHECK(target>0), actual REAL NOT NULL CHECK(actual>=0),
  rest_before_s REAL NOT NULL CHECK(rest_before_s>=0),
  source TEXT NOT NULL CHECK(source IN ('synthetic','bench','sensor','manual')),
  recorded_at TEXT NOT NULL,
  rest_measured INTEGER, station_id INTEGER CHECK(station_id IS NULL OR station_id IN (1,2)), metrics TEXT,
  FOREIGN KEY(user_id,session_id) REFERENCES sessions(user_id,session_id),
  UNIQUE(user_id,session_id,exercise,set_index,source)
);
CREATE TABLE IF NOT EXISTS live_state (
  station_id INTEGER PRIMARY KEY CHECK(station_id IN (1,2)),
  user_id TEXT, rfid_uid TEXT, name TEXT, exercise TEXT, session_id TEXT, set_index INTEGER,
  state TEXT, armed INTEGER, reps INTEGER, half_reps INTEGER, target REAL, elapsed REAL, rest REAL, rest_plan REAL,
  hang REAL, hold_longest REAL, in_position INTEGER, distance REAL, sensor_ok INTEGER, cal_a REAL, cal_b REAL,
  status TEXT NOT NULL DEFAULT 'IDLE', channel TEXT, source TEXT, boot TEXT, device_ms INTEGER, seq INTEGER,
  updated_at TEXT NOT NULL
);
-- Timestamped sensor samples (replay). distance NULL = invalid reading (no echo / rejected).
CREATE TABLE IF NOT EXISTS samples (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  station_id INTEGER NOT NULL CHECK(station_id IN (1,2)), user_id TEXT, session_id TEXT, set_index INTEGER,
  exercise TEXT, state TEXT, device_ms INTEGER NOT NULL, boot TEXT NOT NULL, distance REAL,
  source TEXT NOT NULL CHECK(source IN ('bench','sensor')), received_at TEXT NOT NULL,
  UNIQUE(station_id,boot,device_ms)
);
CREATE INDEX IF NOT EXISTS samples_set ON samples(source,user_id,session_id,exercise,set_index);
CREATE TABLE IF NOT EXISTS set_labels (
  set_id INTEGER PRIMARY KEY REFERENCES sets(id) ON DELETE CASCADE,
  label TEXT NOT NULL CHECK(label IN ('duzgun','yarim','hizli','duzensiz','kopmali')),
  labeled_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS user_limits (
  user_id TEXT NOT NULL, exercise TEXT NOT NULL, min_target REAL NOT NULL, max_target REAL NOT NULL,
  max_step_pct REAL NOT NULL, min_score REAL NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY(user_id,exercise)
);
-- ===== Training plans, target changes, approvals (planner.py) =====
-- mode = which history the plan is based on: demo (synthetic), bench (desk tests), real (sensor+manual). Never mixed.
CREATE TABLE IF NOT EXISTS programs (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  user_id TEXT NOT NULL REFERENCES users(user_id),
  station_id INTEGER NOT NULL CHECK(station_id IN (1,2)),
  mode TEXT NOT NULL CHECK(mode IN ('demo','bench','real')),
  status TEXT NOT NULL CHECK(status IN ('proposed','active','rejected','completed','cancelled')),
  limits TEXT NOT NULL, basis TEXT NOT NULL,          -- JSON: user limits / where the numbers came from
  created_by TEXT NOT NULL, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS programs_user ON programs(user_id,status);
CREATE TABLE IF NOT EXISTS program_items (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  program_id INTEGER NOT NULL REFERENCES programs(id),
  seq INTEGER NOT NULL, exercise TEXT NOT NULL CHECK(exercise IN ('pushup','squat','plank','hang')),
  set_no INTEGER NOT NULL, set_total INTEGER NOT NULL,
  target REAL NOT NULL CHECK(target>0), rest_s REAL NOT NULL CHECK(rest_s>=0),
  status TEXT NOT NULL DEFAULT 'pending' CHECK(status IN ('pending','met','missed')),
  result_set_id INTEGER REFERENCES sets(id), device_target REAL, actual REAL, result_source TEXT, completed_at TEXT,
  UNIQUE(program_id,seq)
);
-- One offer = one thing the athlete decides on (or an already approved target to pass to the device).
CREATE TABLE IF NOT EXISTS target_offers (
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  program_id INTEGER NOT NULL REFERENCES programs(id), item_id INTEGER NOT NULL REFERENCES program_items(id),
  kind TEXT NOT NULL CHECK(kind IN ('program','change','next')),
  user_id TEXT NOT NULL, exercise TEXT NOT NULL, station_id INTEGER NOT NULL CHECK(station_id IN (1,2)),
  target REAL NOT NULL, rest_s REAL NOT NULL, reason TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL CHECK(status IN ('pending','accepted','rejected','superseded')),
  created_at TEXT NOT NULL, decided_at TEXT,
  -- device delivery. *_boot = boot id of the ESP32 that confirmed it: after a reboot it is sent again.
  shown_boot TEXT, applied_boot TEXT, cancelled INTEGER NOT NULL DEFAULT 0,
  attempts INTEGER NOT NULL DEFAULT 0, sent_at REAL, device_msg TEXT
);
CREATE INDEX IF NOT EXISTS offers_station ON target_offers(station_id,user_id,status);
-- Target change history: what a 'change' offer would alter, item by item.
CREATE TABLE IF NOT EXISTS target_changes (
  offer_id INTEGER NOT NULL REFERENCES target_offers(id), item_id INTEGER NOT NULL REFERENCES program_items(id),
  old_target REAL NOT NULL, new_target REAL NOT NULL, old_rest_s REAL NOT NULL, new_rest_s REAL NOT NULL,
  PRIMARY KEY(offer_id,item_id)
);
-- Audit log of user decisions.
CREATE TABLE IF NOT EXISTS approvals (
  id INTEGER PRIMARY KEY AUTOINCREMENT, offer_id INTEGER NOT NULL REFERENCES target_offers(id),
  user_id TEXT NOT NULL, decision TEXT NOT NULL CHECK(decision IN ('accept','reject')),
  via TEXT NOT NULL CHECK(via IN ('web','device')), decided_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS plan_limits (
  user_id TEXT NOT NULL, exercise TEXT NOT NULL, limits TEXT NOT NULL, updated_at TEXT NOT NULL,
  PRIMARY KEY(user_id,exercise)
);
-- Small key/value store (e.g. whether the local demo sample history was already added once).
CREATE TABLE IF NOT EXISTS meta (
  key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL
);
"""
def now():return datetime.datetime.now(datetime.timezone.utc).isoformat()
class _ClosingConnection(sqlite3.Connection):
    """`with connect() as c:` commits (or rolls back) AND closes. A plain sqlite3 connection only commits, which
    leaves the file open: on Windows that locks the database/WAL files (temp test folders could not be deleted)."""
    def __exit__(self,*exc):
        try:return super().__exit__(*exc)
        finally:self.close()
def connect():
    DB.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(DB,timeout=5,factory=_ClosingConnection)
    c.row_factory=sqlite3.Row;c.execute("PRAGMA foreign_keys=ON");c.execute("PRAGMA busy_timeout=5000")
    return c
def _add_missing_columns(c,table,cols):
    have={r[1] for r in c.execute(f"PRAGMA table_info({table})")}
    for name,decl in cols:
        if name not in have:c.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")
def _migrate(c):
    """Bring databases made by earlier versions up to date without losing set records."""
    tables={r[0]:r[1] for r in c.execute("SELECT name,sql FROM sqlite_master WHERE type='table'")}
    # live_state is transient (latest reading per station): the single-row v1 table is replaced.
    if "live_state" in tables and "station_id" not in tables["live_state"]:
        c.execute("DROP TABLE live_state")
    # sets: the v1 CHECK allowed only pullup/hang. SQLite cannot alter a CHECK, so the table is rebuilt.
    if "sets" in tables and "'squat'" not in tables["sets"]:
        have=[r[1] for r in c.execute("PRAGMA table_info(sets)")]
        c.execute("ALTER TABLE sets RENAME TO sets_v1")
        c.executescript(SCHEMA)
        keep=[k for k in have if k in ("id",*COLS,"rest_measured")]
        c.execute(f"INSERT INTO sets ({','.join(keep)}) SELECT {','.join(keep)} FROM sets_v1")
        c.execute("DROP TABLE sets_v1")
def _backup_before_upgrade():
    """Copy an existing database next to itself before the plan/account tables are added for the first time."""
    if not DB.exists() or DB.stat().st_size==0:return None
    with connect() as c:
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:return None
        if "programs" in tables and "meta" in tables:return None   # already on the current schema
        path=DB.with_name(f"{DB.stem}.yedek-{datetime.datetime.now():%Y%m%d-%H%M%S-%f}.sqlite")
        dst=sqlite3.connect(path)
        try:c.backup(dst)
        finally:dst.close()
    return path
def init():
    backup=_backup_before_upgrade()
    if backup:print("Veri tabani guncellenmeden once yedeklendi:",backup.name)
    with connect() as c:
        c.execute("PRAGMA journal_mode=WAL")
        c.execute("PRAGMA foreign_keys=OFF")
        _migrate(c)
        c.executescript(SCHEMA)
        # Older databases from v0.1 lack these columns; add them without losing records.
        _add_missing_columns(c,"users",[("name","TEXT"),("rfid_uid","TEXT"),("role","TEXT NOT NULL DEFAULT 'athlete'"),("password_hash","TEXT")])
        _add_missing_columns(c,"sets",[("rest_measured","INTEGER"),("station_id","INTEGER"),("metrics","TEXT")])
        # Workout sessions (RFID login -> logout at one station). Older rows keep NULL here.
        _add_missing_columns(c,"sessions",[("station_id","INTEGER"),("started_at","TEXT"),("ended_at","TEXT"),("source","TEXT")])
        # flow: 'offer' = earlier athlete-approval flow (OFFER/APPLY), 'coach' = AI proposal -> coach approval -> PROG to the device
        _add_missing_columns(c,"programs",[("flow","TEXT NOT NULL DEFAULT 'offer'"),("source_session","TEXT"),("summary","TEXT"),
                                           ("approved_by","TEXT"),("approved_at","TEXT"),("delivered_at","TEXT"),("delivered_station","INTEGER")])
        _add_missing_columns(c,"live_state",[("prog_id","INTEGER"),("set_no","INTEGER"),("set_total","INTEGER")])
        c.execute("CREATE UNIQUE INDEX IF NOT EXISTS users_rfid_uid ON users(rfid_uid) WHERE rfid_uid IS NOT NULL")
        c.execute("PRAGMA foreign_keys=ON")
def normalize(d,source):
    if source not in SOURCES:raise ValueError("Invalid source")
    if d.get("exercise") not in EXERCISES:raise ValueError("Invalid exercise")
    r={k:str(d[k]) for k in ("user_id","session_id")}
    if any(not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",v) for v in r.values()):raise ValueError("Invalid user/session ID")
    r["set_index"]=int(d["set_index"])
    for k in ("target","actual","rest_before_s"):
        r[k]=float(d[k])
        if not math.isfinite(r[k]):raise ValueError("Invalid number")
    if r["set_index"]<1 or r["target"]<=0 or r["actual"]<0 or r["rest_before_s"]<0:raise ValueError("Invalid range")
    r.update(exercise=d["exercise"],source=source,recorded_at=d.get("recorded_at",now()))
    rm=d.get("rest_measured")
    if rm in (None,""):r["rest_measured"]=None
    elif rm in (True,1,"1","true","True"):r["rest_measured"]=1
    elif rm in (False,0,"0","false","False"):r["rest_measured"]=0
    else:raise ValueError("Invalid rest_measured")
    st=d.get("station_id")
    if st in (None,""):r["station_id"]=None
    else:
        st=int(st)
        if st not in STATIONS:raise ValueError("Invalid station_id")
        r["station_id"]=st
    m=d.get("metrics")
    if m in (None,""):r["metrics"]=None
    else:
        if isinstance(m,str):m=json.loads(m)
        if not isinstance(m,dict):raise ValueError("Invalid metrics")
        clean={}
        for k,v in m.items():
            if not re.fullmatch(r"[a-z_]{1,32}",str(k)):raise ValueError("Invalid metrics key")
            if v is None or isinstance(v,bool):clean[k]=v
            elif isinstance(v,(int,float)) and math.isfinite(v):clean[k]=v
            else:raise ValueError("Invalid metrics value")
        for extra in ("cal","reps"):
            if extra in d and isinstance(d[extra],list):clean[extra]=_num_list(d[extra])
        r["metrics"]=json.dumps(clean,separators=(",",":"))
    return r
def _num_list(v,depth=0):
    if depth>1 or len(v)>60:raise ValueError("Invalid list")
    out=[]
    for x in v:
        if isinstance(x,list):out.append(_num_list(x,depth+1))
        elif isinstance(x,(int,float)) and not isinstance(x,bool) and math.isfinite(x):out.append(x)
        else:raise ValueError("Invalid list value")
    return out
def insert(d,source):
    if d.get("rfid_uid"):
        u=user_by_uid(d["rfid_uid"])
        if u is None:raise ValueError("Unknown RFID card: register it first")
        d={**d,"user_id":u["user_id"]}
    r=normalize(d,source)
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)",(r["user_id"],))
        c.execute("INSERT OR IGNORE INTO sessions(user_id,session_id) VALUES(?,?)",(r["user_id"],r["session_id"]))
        cols=COLS+EXTRA
        cur=c.execute(f"INSERT OR IGNORE INTO sets ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",[r[k] for k in cols])
        return cur.rowcount==1
def import_demo():
    with (ROOT/"data"/"demo.csv").open(newline="",encoding="utf-8") as f:
        return sum(insert(r,"synthetic") for r in csv.DictReader(f))
PLAN_METRICS=("full_reps","half_reps","rejected_reps","rep_time_mean_s","rom_mean_cm","consistency","hold_breaks","hold_stability_cm")
def import_demo_plan():
    """Synthetic athletes P00.. with motion metrics (ai/generate_plan_demo.py), for the capacity regressor. One transaction."""
    n=0
    with (ROOT/"data"/"demo_plan.csv").open(newline="",encoding="utf-8") as f,connect() as c:
        cols=COLS+EXTRA
        for r in csv.DictReader(f):
            m={k:float(r[k]) for k in PLAN_METRICS if r[k]!=""}
            x=normalize({**{k:r[k] for k in COLS},"metrics":m or None},"synthetic")
            c.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)",(x["user_id"],))
            c.execute("INSERT OR IGNORE INTO sessions(user_id,session_id) VALUES(?,?)",(x["user_id"],x["session_id"]))
            n+=c.execute(f"INSERT OR IGNORE INTO sets ({','.join(cols)}) VALUES ({','.join('?' for _ in cols)})",[x[k] for k in cols]).rowcount
    return n
def rows(source=None,limit=None,extra=False):
    sql="SELECT "+",".join(COLS+(EXTRA if extra else []))+" FROM sets"; params=[]
    if source is not None:
        ss=[source] if isinstance(source,str) else list(source)
        sql+=" WHERE source IN ("+",".join("?" for _ in ss)+")";params+=ss
    sql+=" ORDER BY recorded_at DESC,id DESC"
    if limit is not None: sql+=" LIMIT ?";params.append(limit)
    with connect() as c:return [dict(r) for r in c.execute(sql,params)]
def _sources(source):
    return [source] if isinstance(source,str) else list(source)
def source_users(source):
    """Users that have sets in one source group, for the history chart (separate from RFID users())."""
    ss=_sources(source)
    sql="SELECT s.user_id,u.name,count(*) AS sets FROM sets s LEFT JOIN users u ON u.user_id=s.user_id WHERE s.source IN ("+",".join("?" for _ in ss)+") GROUP BY s.user_id ORDER BY s.user_id"
    with connect() as c:return [dict(r) for r in c.execute(sql,ss)]
def user_exists(user_id):
    with connect() as c:return c.execute("SELECT 1 FROM users WHERE user_id=?",(str(user_id),)).fetchone() is not None
def user_name(user_id):
    with connect() as c:
        r=c.execute("SELECT name FROM users WHERE user_id=?",(user_id,)).fetchone()
        return r[0] if r else None
def user_sets(user,source,exercise=None):
    """Chronological sets of one user for one source group (oldest first)."""
    ss=_sources(source);params=[user]+ss
    sql="SELECT "+",".join(COLS+EXTRA)+" FROM sets WHERE user_id=? AND source IN ("+",".join("?" for _ in ss)+")"
    if exercise is not None:sql+=" AND exercise=?";params.append(exercise)
    sql+=" ORDER BY recorded_at,id"
    with connect() as c:return [dict(r) for r in c.execute(sql,params)]
def counts():
    with connect() as c:return {r[0]:r[1] for r in c.execute("SELECT source,count(*) FROM sets GROUP BY source")}
# ---- Live state (one row per station) ----
LIVE_FIELDS=("user_id","rfid_uid","name","exercise","session_id","set_index","state","armed","reps","half_reps","target",
             "elapsed","rest","rest_plan","hang","hold_longest","in_position","distance","sensor_ok","cal_a","cal_b",
             "status","channel","source","boot","device_ms","seq","prog_id","set_no","set_total")
def live_station(station_id,**f):
    """Upsert the latest live reading of one station. Only the given fields change."""
    if station_id not in STATIONS:raise ValueError("Invalid station_id")
    bad=set(f)-set(LIVE_FIELDS)
    if bad:raise ValueError(f"Unknown live fields {bad}")
    f["updated_at"]=now()
    if "status" not in f and "state" in f:f["status"]=f["state"]
    cols=list(f)
    with connect() as c:
        c.execute(f"INSERT INTO live_state(station_id,{','.join(cols)}) VALUES(?,{','.join('?' for _ in cols)}) "
                  f"ON CONFLICT(station_id) DO UPDATE SET {','.join(k+'=excluded.'+k for k in cols)}",[station_id,*f.values()])
def live(distance=None,reps=0,hang=0,status="IDLE",rest=None,station_id=1):
    """v1 single-station API (old firmware text lines). rest: live rest timer or None."""
    live_station(station_id,distance=distance,reps=reps,hang=hang,status=status,rest=rest)
def live_user(user_id=None,rfid_uid=None,station_id=1):
    """Remember the last card scanned at a station (user_id None = unknown card)."""
    live_station(station_id,user_id=user_id,rfid_uid=rfid_uid)
def get_live(station_id=1):
    with connect() as c:
        r=c.execute("SELECT l.*,u.name AS user_name FROM live_state l LEFT JOIN users u ON u.user_id=l.user_id WHERE l.station_id=?",(station_id,)).fetchone()
        return dict(r) if r else {}
def all_live():
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT l.*,u.name AS user_name FROM live_state l LEFT JOIN users u ON u.user_id=l.user_id ORDER BY l.station_id")]
def set_all_status(status):
    with connect() as c:c.execute("UPDATE live_state SET status=?,updated_at=?",(status,now()))
# ---- Timestamped samples (replay) ----
def add_samples(rows):
    """rows: dicts with station_id,user_id,session_id,set_index,exercise,state,device_ms,boot,distance,source.
    Duplicates (same station, boot, device time: USB and Wi-Fi both active) are ignored."""
    if not rows:return 0
    t=now()
    with connect() as c:
        cur=c.executemany("INSERT OR IGNORE INTO samples(station_id,user_id,session_id,set_index,exercise,state,device_ms,boot,distance,source,received_at) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
            [(r["station_id"],r.get("user_id"),r.get("session_id"),r.get("set_index"),r.get("exercise"),r.get("state"),int(r["device_ms"]),r["boot"],r.get("distance"),r["source"],t) for r in rows])
        return cur.rowcount
def prune_samples(keep_minutes=10):
    """Samples outside a set (IDLE/REST) are only for the live chart: keep the last minutes."""
    cutoff=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(minutes=keep_minutes)).isoformat()
    with connect() as c:return c.execute("DELETE FROM samples WHERE state<>'RUN' AND received_at<?",(cutoff,)).rowcount
def recent_samples(after_id=0,limit=600):
    with connect() as c:
        if after_id<=0:   # first call: last few seconds only
            m=c.execute("SELECT COALESCE(MAX(id),0) FROM samples").fetchone()[0];after_id=max(0,m-150)
        return [dict(r) for r in c.execute("SELECT id,station_id,device_ms,boot,distance,state FROM samples WHERE id>? ORDER BY id LIMIT ?",(after_id,limit))]
def sample_rates(seconds=5):
    """Measurements received per second and station over the last seconds (data-flow indicator on the live page)."""
    cutoff=(datetime.datetime.now(datetime.timezone.utc)-datetime.timedelta(seconds=seconds)).isoformat()
    with connect() as c:
        return {r[0]:round(r[1]/seconds,1) for r in c.execute("SELECT station_id,count(*) FROM samples WHERE received_at>=? GROUP BY station_id",(cutoff,))}
def dataset_summary():
    """Set counts per source and exercise (Model Lab). Sources are reported separately, never summed together."""
    out={}
    with connect() as c:
        for src,sets,users,first,last in c.execute("SELECT source,count(*),count(DISTINCT user_id),min(recorded_at),max(recorded_at) FROM sets GROUP BY source"):
            out[src]={"sets":sets,"users":users,"first":first,"last":last,"per_exercise":{}}
        for src,ex,n in c.execute("SELECT source,exercise,count(*) FROM sets GROUP BY source,exercise"):
            out[src]["per_exercise"][ex]=n
    return out
def set_row(set_id):
    with connect() as c:
        r=c.execute("SELECT s.*,l.label FROM sets s LEFT JOIN set_labels l ON l.set_id=s.id WHERE s.id=?",(set_id,)).fetchone()
        return dict(r) if r else None
def find_set(r,source):
    """Row id of a stored set by its unique key."""
    with connect() as c:
        x=c.execute("SELECT * FROM sets WHERE user_id=? AND session_id=? AND exercise=? AND set_index=? AND source=?",(r["user_id"],r["session_id"],r["exercise"],int(r["set_index"]),source)).fetchone()
        return dict(x) if x else None
def set_samples(r):
    """Samples of one completed set: same source, user, session, exercise, set index and station."""
    src=r["source"]
    if src not in ("bench","sensor"):return []
    sql="SELECT device_ms,boot,distance FROM samples WHERE source=? AND user_id=? AND session_id=? AND exercise=? AND set_index=? AND state='RUN'"
    p=[src,r["user_id"],r["session_id"],r["exercise"],r["set_index"]]
    if r.get("station_id"):sql+=" AND station_id=?";p.append(r["station_id"])
    with connect() as c:return [dict(x) for x in c.execute(sql+" ORDER BY boot,device_ms",p)]
def replay_sets(source,limit=60,user=None):
    if source not in ("bench","sensor"):raise ValueError("Replay exists only for bench/sensor records")
    sql="""SELECT s.id,s.user_id,s.session_id,s.set_index,s.exercise,s.target,s.actual,s.station_id,s.recorded_at,s.source,l.label,
      (SELECT count(*) FROM samples m WHERE m.source=s.source AND m.user_id=s.user_id AND m.session_id=s.session_id AND m.exercise=s.exercise
         AND m.set_index=s.set_index AND m.state='RUN' AND (s.station_id IS NULL OR m.station_id=s.station_id)) AS n_samples
      FROM sets s LEFT JOIN set_labels l ON l.set_id=s.id WHERE s.source=? AND (? IS NULL OR s.user_id=?) ORDER BY s.recorded_at DESC,s.id DESC LIMIT ?"""
    with connect() as c:return [dict(r) for r in c.execute(sql,(source,user,user,limit)) if r["n_samples"]>0]
def label_set(set_id,label):
    if label not in LABELS:raise ValueError("Invalid label")
    r=set_row(int(set_id))
    if r is None:raise ValueError("Unknown set")
    if r["source"] not in ("bench","sensor","manual"):raise ValueError("Synthetic records are never labelled for the motion model")
    with connect() as c:c.execute("INSERT INTO set_labels VALUES(?,?,?) ON CONFLICT(set_id) DO UPDATE SET label=excluded.label,labeled_at=excluded.labeled_at",(r["id"],label,now()))
def labelled_sets(source):
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT s.*,l.label FROM sets s JOIN set_labels l ON l.set_id=s.id WHERE s.source=? ORDER BY s.recorded_at",(source,))]
# ---- User-defined limits for AI target suggestions ----
def save_limits(user_id,exercise,min_target,max_target,max_step_pct,min_score):
    check_user_id(user_id)
    if exercise not in EXERCISES:raise ValueError("Invalid exercise")
    v=[float(min_target),float(max_target),float(max_step_pct),float(min_score)]
    if not all(math.isfinite(x) for x in v) or not (0<v[0]<=v[1]<=1000) or not (0<v[2]<=100) or not (0.3<=v[3]<=0.95):raise ValueError("Invalid limits")
    with connect() as c:c.execute("INSERT INTO user_limits VALUES(?,?,?,?,?,?,?) ON CONFLICT(user_id,exercise) DO UPDATE SET min_target=excluded.min_target,max_target=excluded.max_target,max_step_pct=excluded.max_step_pct,min_score=excluded.min_score,updated_at=excluded.updated_at",(user_id,exercise,*v,now()))
def get_limits(user_id,exercise):
    with connect() as c:
        r=c.execute("SELECT * FROM user_limits WHERE user_id=? AND exercise=?",(user_id,exercise)).fetchone()
        return dict(r) if r else None
def station_sets(source,station_id=None,limit=40):
    sql="SELECT s.id,"+",".join("s."+k for k in COLS+EXTRA)+",l.label FROM sets s LEFT JOIN set_labels l ON l.set_id=s.id WHERE s.source=?";p=[source]
    if station_id is not None:sql+=" AND s.station_id=?";p.append(station_id)
    sql+=" ORDER BY s.recorded_at DESC,s.id DESC LIMIT ?";p.append(limit)
    with connect() as c:return [dict(r) for r in c.execute(sql,p)]
# ---- Password hashing & accounts (coach / athlete) ----
ROLES=("coach","athlete")
def hash_password(password):
    if not isinstance(password,str) or len(password)<1:raise ValueError("Invalid password")
    salt=secrets.token_bytes(16)
    dk=hashlib.pbkdf2_hmac("sha256",password.encode("utf-8"),salt,120000)
    return f"pbkdf2${salt.hex()}${dk.hex()}"
def verify_password(password,stored):
    if not isinstance(password,str) or not isinstance(stored,str):return False
    parts=stored.split("$")
    if len(parts)!=3 or parts[0]!="pbkdf2":return False
    try:salt=bytes.fromhex(parts[1]);want=bytes.fromhex(parts[2])
    except ValueError:return False
    got=hashlib.pbkdf2_hmac("sha256",password.encode("utf-8"),salt,120000)
    return hmac.compare_digest(got,want)
def set_account(user_id,password=None,role=None,name=None):
    user_id=check_user_id(user_id)
    if role is not None and role not in ROLES:raise ValueError("Invalid role")
    if name is not None:
        name=str(name).strip()
        if not 0<len(name)<=40 or any(ord(ch)<32 for ch in name):raise ValueError("Invalid name")
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id,role) VALUES(?,?)",(user_id,role or "athlete"))
        if role is not None:c.execute("UPDATE users SET role=? WHERE user_id=?",(role,user_id))
        if name is not None:c.execute("UPDATE users SET name=? WHERE user_id=?",(name,user_id))
        if password is not None:c.execute("UPDATE users SET password_hash=? WHERE user_id=?",(hash_password(password),user_id))
        r=c.execute("SELECT user_id,name,role,rfid_uid FROM users WHERE user_id=?",(user_id,)).fetchone()
        return dict(r) if r else None
def authenticate(user_id,password):
    if not isinstance(user_id,str) or not isinstance(password,str) or not user_id.strip() or not password:return None
    with connect() as c:
        key=user_id.strip()
        # Login with the user ID (U01, coach) or the display name ("User 1", "user1", "Coach"); the ID wins on a clash.
        r=c.execute("""SELECT user_id,name,role,rfid_uid,password_hash FROM users
                       WHERE LOWER(user_id)=LOWER(?) OR (name IS NOT NULL AND REPLACE(LOWER(name),' ','')=REPLACE(LOWER(?),' ',''))
                       ORDER BY LOWER(user_id)=LOWER(?) DESC LIMIT 1""",(key,key,key)).fetchone()
    if not r or not r["password_hash"]:return None
    if not verify_password(password,r["password_hash"]):return None
    return {"user_id":r["user_id"],"name":r["name"],"role":r["role"] or "athlete","rfid_uid":r["rfid_uid"]}
def ensure_default_coach():
    with connect() as c:
        row=c.execute("SELECT 1 FROM users WHERE role='coach' LIMIT 1").fetchone()
    if row is None:
        set_account("coach","coach123","coach","Antrenör")
def ensure_athlete_password(user_id,default_password="1234"):
    with connect() as c:
        r=c.execute("SELECT password_hash FROM users WHERE user_id=?",(user_id,)).fetchone()
        if r and r["password_hash"] is None:
            c.execute("UPDATE users SET password_hash=? WHERE user_id=?",(hash_password(default_password),user_id))
            return True
    return False
# ---- RFID card <-> user mapping ----
def normalize_uid(uid):
    """RC522 UIDs are 4, 7 or 10 bytes. Store as uppercase hex without separators."""
    u=re.sub(r"[\s:-]","",str(uid)).upper()
    if not re.fullmatch(r"[0-9A-F]{8}|[0-9A-F]{14}|[0-9A-F]{20}",u):raise ValueError("Invalid RFID UID")
    return u
def check_user_id(user_id):
    user_id=str(user_id)
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,32}",user_id):raise ValueError("Invalid user ID")
    return user_id
def register_card(uid,user_id,name=None,password=None):
    """Create/update a user and assign a card. A card belongs to one user; reassigning moves it."""
    uid=normalize_uid(uid);user_id=check_user_id(user_id)
    if name is not None:
        name=str(name).strip()
        if not 0<len(name)<=40 or any(ord(ch)<32 for ch in name):raise ValueError("Invalid name")
    with connect() as c:
        c.execute("UPDATE users SET rfid_uid=NULL WHERE rfid_uid=? AND user_id<>?",(uid,user_id))
        c.execute("INSERT INTO users(user_id,name,rfid_uid,role) VALUES(?,?,?,'athlete') ON CONFLICT(user_id) DO UPDATE SET rfid_uid=excluded.rfid_uid,name=COALESCE(excluded.name,users.name)",(user_id,name,uid))
        if password:
            c.execute("UPDATE users SET password_hash=?,role='athlete' WHERE user_id=?",(hash_password(str(password)),user_id))
    return user_by_uid(uid)
def unregister_card(uid):
    with connect() as c:return c.execute("UPDATE users SET rfid_uid=NULL WHERE rfid_uid=?",(normalize_uid(uid),)).rowcount==1
def user_by_uid(uid):
    with connect() as c:
        r=c.execute("SELECT user_id,name,rfid_uid FROM users WHERE rfid_uid=?",(normalize_uid(uid),)).fetchone()
        return dict(r) if r else None
def users():
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT u.user_id,u.name,u.rfid_uid,count(s.id) AS sets FROM users u LEFT JOIN sets s ON s.user_id=u.user_id AND s.source<>'synthetic' WHERE COALESCE(u.role,'athlete')<>'coach' GROUP BY u.user_id HAVING u.rfid_uid IS NOT NULL OR u.name IS NOT NULL OR sets>0 ORDER BY u.user_id")]
# ---- Workout sessions (one RFID login at one station) ----
DEVICE_SOURCES=("bench","sensor","manual")   # measured on the device / typed by hand; 'synthetic' = sample/demo data
def start_session(user_id,session_id,station_id,source):
    user_id=check_user_id(user_id);session_id=check_user_id(session_id)
    with connect() as c:
        c.execute("INSERT OR IGNORE INTO users(user_id) VALUES (?)",(user_id,))
        c.execute("""INSERT INTO sessions(user_id,session_id,station_id,started_at,source) VALUES(?,?,?,?,?)
                     ON CONFLICT(user_id,session_id) DO UPDATE SET station_id=COALESCE(sessions.station_id,excluded.station_id),
                     started_at=COALESCE(sessions.started_at,excluded.started_at),source=COALESCE(sessions.source,excluded.source)""",
                  (user_id,session_id,station_id,now(),source))
def end_session(user_id,session_id,station_id,source):
    """Close a session. True only the first time (USB and Wi-Fi may both deliver the logout event)."""
    start_session(user_id,session_id,station_id,source)
    with connect() as c:
        return c.execute("UPDATE sessions SET ended_at=? WHERE user_id=? AND session_id=? AND ended_at IS NULL",(now(),user_id,session_id)).rowcount==1
def session_sets(user_id,session_id,sources=DEVICE_SOURCES):
    ss=_sources(sources)
    with connect() as c:
        return [dict(r) for r in c.execute("SELECT id,"+",".join(COLS+EXTRA)+" FROM sets WHERE user_id=? AND session_id=? AND source IN ("+
                                           ",".join("?" for _ in ss)+") ORDER BY recorded_at,id",[user_id,session_id,*ss])]
def session_info(user_id,session_id):
    with connect() as c:
        r=c.execute("SELECT * FROM sessions WHERE user_id=? AND session_id=?",(user_id,session_id)).fetchone()
        return dict(r) if r else None
# ---- meta ----
def meta_get(key):
    with connect() as c:
        r=c.execute("SELECT value FROM meta WHERE key=?",(key,)).fetchone()
        return r[0] if r else None
def meta_set(key,value):
    with connect() as c:c.execute("INSERT INTO meta VALUES(?,?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",(key,str(value),now()))
def athletes():
    """Athlete accounts shown on the dashboards: role athlete with an RFID card or a name (sample/demo-only IDs excluded)."""
    with connect() as c:
        return [dict(r) for r in c.execute("""SELECT user_id,name,rfid_uid FROM users WHERE COALESCE(role,'athlete')='athlete'
                   AND (rfid_uid IS NOT NULL OR name IS NOT NULL) ORDER BY user_id""")]
def export_csv(path,source):
    with open(path,"w",newline="",encoding="utf-8") as f:
        w=csv.DictWriter(f,fieldnames=COLS);w.writeheader();w.writerows(reversed(rows(source)))
if __name__=="__main__":
    init(); print("Database created:",DB)
