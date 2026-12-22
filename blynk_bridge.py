"""Optional Blynk Cloud bridge (OFF by default): pushes the current state of the two stations to Blynk virtual pins
with the Blynk HTTPS Device API (batch update). The ESP32 firmware is not involved; the data comes from SQLite.

    V0..V4  station 1: exercise, distance (cm), reps or seconds, target, state
    V5..V9  station 2: same order

Configuration (environment variables; the token is NEVER written in source code or committed):
    BLYNK_AUTH_TOKEN   Device Auth Token from Blynk.Console (required to enable)
    BLYNK_SERVER       server address, e.g. fra1.blynk.cloud (default blynk.cloud). https is always used;
                       plain http is accepted only for 127.0.0.1/localhost (mock server in tests)
    BLYNK_INTERVAL_S   update interval in seconds (default 15, minimum 5)

Enable: python app.py --blynk   (or CLIMBTRACK_BLYNK=1).   Check without sending: python blynk_bridge.py --dry-run

Rules:
- Only the ten pins above are sent: no RFID UID, user ID, name, password or other personal data.
- A station whose last live message is older than STALE_S (or whose USB bridge closed) is sent as offline:
  numbers -1, exercise "-", state "BAĞLANTI YOK". An invalid measurement (sensor_ok false / out of range) is sent as
  distance -1 with state "SENSÖR YOK". -1 always means "no valid value" (configure the datastreams with min -1).
- One HTTPS request per interval at most, and only the pins whose value changed since the last successful update.
  Failures back off (up to 5 minutes) and are retried with the full set of changed pins.
- Runs in a daemon thread with a short timeout; errors are caught and only counted, so the dashboard, the USB bridge
  and the sensor measurements are never blocked or stopped by Blynk.
"""
import argparse,datetime,json,os,threading,time,urllib.error,urllib.parse,urllib.request

STALE_S=2.5                 # same rule as the dashboard: no live message for 2.5 s = not connected
MIN_INTERVAL_S=5.0
DEFAULT_INTERVAL_S=15.0
MAX_BACKOFF_S=300.0
TIMEOUT_S=5.0
EXN={"pushup":"Şınav","squat":"Squat","plank":"Plank","hang":"Hangboard","pullup":"Barfiks"}
REP={"pushup","squat","pullup"}
PINS={1:("V0","V1","V2","V3","V4"),2:("V5","V6","V7","V8","V9")}
ALL_PINS=tuple(p for i in (1,2) for p in PINS[i])

def _age(row,now):
    try:return now-datetime.datetime.fromisoformat(row["updated_at"]).timestamp()
    except (KeyError,TypeError,ValueError):return None

def _num(v):
    try:v=float(v)
    except (TypeError,ValueError):return None
    return v if v==v and abs(v)<1e6 else None

def station_values(row,now=None):
    """Five Blynk values for one live_state row (or None = never seen). Only non-personal fields are read."""
    now=time.time() if now is None else now
    age=_age(row,now) if row else None
    if not row or age is None or age>STALE_S or row.get("status")=="DISCONNECTED":
        return ["-",-1,-1,-1,"BAĞLANTI YOK"]
    ex=row.get("exercise");run=row.get("state")=="RUN"
    exname=EXN.get(ex,"-")
    d=_num(row.get("distance"))
    sensor_ok=bool(row.get("sensor_ok")) and d is not None and 2<=d<=400
    dist=round(d,1) if sensor_ok else -1
    if run:count=int(row.get("reps") or 0) if ex in REP else round(_num(row.get("hold_longest")) or 0.0,1)
    else:count=0
    target=_num(row.get("target"));target=(int(target) if ex in REP else round(target,1)) if target is not None and target>0 else -1
    if not sensor_ok:state="SENSÖR YOK"
    elif run:state="SET SÜRÜYOR" if row.get("armed") else "BAŞLANGIÇ POZ."
    elif row.get("state")=="REST":state="DİNLENME"
    elif row.get("user_id"):state="HAZIR"
    else:state="BOŞ"
    return [exname,dist,count,target,state]

def build_payload(rows,now=None):
    """{"V0":...,"V9":...} from db.all_live() rows. Nothing else is ever put in the payload."""
    by={r.get("station_id"):r for r in rows}
    out={}
    for st in (1,2):out.update(zip(PINS[st],station_values(by.get(st),now)))
    return out

def _base_url(server):
    server=(server or "blynk.cloud").strip().rstrip("/")
    if server.startswith("http://"):
        host=urllib.parse.urlparse(server).hostname
        if host not in ("127.0.0.1","localhost"):raise ValueError("BLYNK_SERVER must use https (http only for a local mock)")
        return server
    if server.startswith("https://"):return server
    return "https://"+server

def interval_from_env(env=None):
    env=os.environ if env is None else env
    try:v=float(env.get("BLYNK_INTERVAL_S",DEFAULT_INTERVAL_S))
    except ValueError:v=DEFAULT_INTERVAL_S
    if v!=v:v=DEFAULT_INTERVAL_S
    return max(MIN_INTERVAL_S,v)

class BlynkBridge:
    def __init__(self,token,server=None,interval=DEFAULT_INTERVAL_S,read_rows=None,opener=None):
        if not token:raise ValueError("BLYNK_AUTH_TOKEN is not set")
        self._token=token;self.base=_base_url(server);self.interval=max(MIN_INTERVAL_S,float(interval))
        if read_rows is None:
            import db
            read_rows=db.all_live
        self.read_rows=read_rows;self._open=opener or urllib.request.urlopen
        self.sent={}                       # last values Blynk accepted
        self.failures=0;self.requests=0;self.ok_requests=0;self.skipped=0
        self.last_ok=None;self.last_error=None;self.last_attempt=None
        self._stop=threading.Event();self._thread=None;self._lock=threading.Lock()
    def __repr__(self):return f"BlynkBridge(server={self.base!r}, interval={self.interval}, token=***)"
    def url(self,values):
        return self.base+"/external/api/batch/update?"+urllib.parse.urlencode({"token":self._token,**values})
    def tick(self,now=None):
        """One update step. Returns 'sent', 'unchanged' or 'error'. Never raises."""
        with self._lock:
            try:payload=build_payload(self.read_rows(),now)
            except Exception as e:                       # database busy etc.: try again next interval
                self.failures+=1;self.last_error=f"read: {type(e).__name__}";return "error"
            changed={k:v for k,v in payload.items() if self.sent.get(k,object())!=v}
            if not changed:self.skipped+=1;return "unchanged"
            self.requests+=1;self.last_attempt=time.time()
            try:
                with self._open(urllib.request.Request(self.url(changed),method="GET"),timeout=TIMEOUT_S) as r:
                    code=r.status
                if code!=200:raise urllib.error.HTTPError(self.base,code,"status",None,None)
            except urllib.error.HTTPError as e:
                self.failures+=1;self.last_error=f"HTTP {e.code}"+(" (token or datastream rejected)" if e.code in (400,401,403) else "");return "error"
            except Exception as e:                       # offline, DNS, timeout, TLS ...
                self.failures+=1;self.last_error=type(e).__name__;return "error"
            self.sent.update(changed);self.failures=0;self.ok_requests+=1;self.last_ok=time.time();self.last_error=None
            return "sent"
    def next_delay(self):
        return self.interval if not self.failures else min(MAX_BACKOFF_S,self.interval*(2**min(self.failures,6)))
    def _run(self):
        while not self._stop.is_set():
            self.tick()
            self._stop.wait(self.next_delay())
    def start(self):
        if self._thread is None:
            self._thread=threading.Thread(target=self._run,name="blynk-bridge",daemon=True);self._thread.start()
        return self
    def stop(self,send_offline=True):
        """Stop the thread; best effort: mark both stations offline so Blynk does not keep showing old values as live."""
        self._stop.set()
        if self._thread:self._thread.join(timeout=TIMEOUT_S+1)
        if send_offline:
            self.read_rows=lambda:[]
            self.tick()
    def status(self):
        return {"enabled":True,"server":self.base,"interval_s":self.interval,"requests":self.requests,"ok_requests":self.ok_requests,
                "skipped_unchanged":self.skipped,"consecutive_failures":self.failures,"last_error":self.last_error,
                "last_ok":self.last_ok,"last_values":dict(self.sent),"running":bool(self._thread and self._thread.is_alive())}

def from_env(env=None,**kw):
    """Bridge from environment variables, or None when no token is set (integration stays off)."""
    env=os.environ if env is None else env
    token=env.get("BLYNK_AUTH_TOKEN","").strip()
    if not token:return None
    return BlynkBridge(token,env.get("BLYNK_SERVER") or None,interval_from_env(env),**kw)

def enabled_by_env(env=None):
    env=os.environ if env is None else env
    return env.get("CLIMBTRACK_BLYNK","").strip().lower() in ("1","true","yes","on")

def main():
    p=argparse.ArgumentParser(description="ClimbTrack -> Blynk Cloud bridge (normally started by app.py --blynk)")
    p.add_argument("--dry-run",action="store_true",help="print the payload that would be sent; no network, no token needed")
    p.add_argument("--once",action="store_true",help="send one update and exit")
    a=p.parse_args()
    import db
    db.init()
    if a.dry_run:print(json.dumps(build_payload(db.all_live()),ensure_ascii=False,indent=1));return
    b=from_env()
    if b is None:raise SystemExit("BLYNK_AUTH_TOKEN is not set: Blynk integration stays off.")
    print(b,flush=True)
    if a.once:print(b.tick(),json.dumps(b.status(),ensure_ascii=False));return
    b.start()
    try:
        while True:time.sleep(b.interval);print(json.dumps({k:v for k,v in b.status().items() if k!="last_values"},ensure_ascii=False),flush=True)
    except KeyboardInterrupt:b.stop()

if __name__=="__main__":main()
