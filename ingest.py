"""One message handler for both transports (USB bridge and Wi-Fi HTTP ingest).

The ESP32 sends one JSON object per line (USB) or a {"type":"batch","messages":[...]} body (Wi-Fi):
  live  -> live_state row of that station + timestamped samples (replay). Never a set record.
  set   -> completed set; stored in `sets` only if valid, with station_id and motion metrics.
  rfid  -> card lookup in SQLite; reply command tells the firmware which user the card belongs to.
  event -> user assignment / set start (updates live_state).
  offer_ack / offer_reply / target_applied / offer_cancelled -> training plan targets (planner.py, KOMUT_PROTOKOLU.md).
Plan commands for a station (OFFER, APPLY, OFFERCANCEL) are returned with its live messages, so USB and Wi-Fi both carry them.
Messages without station_id come from the earlier single-station firmware and are treated as station 1
(old reply format CARDUSER/NAME/CARD UNKNOWN is kept for it).
Returns {"stored": bool|None, "commands": [str], "note": str}. Commands are plain ASCII lines for the firmware.
"""
import re
import db,planner

_SAFE=re.compile(r"[A-Za-z0-9_-]{1,32}")
_prune_counter=0

def _station(d):
    s=d.get("station_id")
    if s is None:return None
    s=int(s)
    if s not in db.STATIONS:raise ValueError("Invalid station_id")
    return s

def _num(v):
    if v is None or isinstance(v,bool):return None
    try:v=float(v)
    except (TypeError,ValueError):return None
    return v if v==v and abs(v)<1e6 else None

def oled_name(name):
    """OLED font is ASCII: transliterate Turkish letters, keep [A-Za-z0-9 -_.], max 20 chars."""
    name=(name or "").translate(str.maketrans("çğıöşüÇĞİÖŞÜ","cgiosuCGIOSU"))
    return "".join(ch for ch in name if ch.isascii() and (ch.isalnum() or ch in " -_."))[:20].strip()

def handle_live(d,source,channel):
    st=_station(d) or 1
    user=d.get("user_id")
    if user is not None and not _SAFE.fullmatch(str(user)):raise ValueError("Invalid user_id")
    session=d.get("session_id") or None
    if session is not None and not _SAFE.fullmatch(str(session)):raise ValueError("Invalid session_id")
    ex=d.get("exercise")
    if ex not in db.EXERCISES:raise ValueError("Invalid exercise")
    state=d.get("state") if d.get("state") in ("IDLE","RUN","REST") else "IDLE"
    boot=str(d.get("boot") or "0000")[:8]
    if not re.fullmatch(r"[0-9A-Fa-f]{1,8}",boot):raise ValueError("Invalid boot id")
    uid=d.get("rfid_uid") or None
    cal=d.get("cal") if isinstance(d.get("cal"),list) and len(d.get("cal"))==2 else [None,None]
    set_index=int(d["set_index"]) if d.get("set_index") is not None else None
    db.live_station(st,user_id=user,rfid_uid=uid,name=oled_name(d.get("name")) or None,exercise=ex,session_id=session,
        set_index=set_index,state=state,armed=1 if d.get("armed") else 0,reps=int(d.get("repetition_count") or 0),
        half_reps=int(d.get("half_reps") or 0),target=_num(d.get("target")),elapsed=_num(d.get("elapsed_time")),
        rest=_num(d.get("rest_time")),rest_plan=_num(d.get("rest_plan")),hang=_num(d.get("hold_time")),
        hold_longest=_num(d.get("hold_longest")),in_position=1 if d.get("in_position") else 0,
        distance=_num(d.get("distance")),sensor_ok=1 if d.get("sensor_ok") else 0,cal_a=_num(cal[0]),cal_b=_num(cal[1]),
        channel=channel,source=source,boot=boot,device_ms=int(d.get("ms") or 0),seq=int(d.get("seq") or 0))
    rows=[]
    for s in d.get("samples") or []:
        if not (isinstance(s,list) and len(s)==2):continue
        ms=_num(s[0]);dist=_num(s[1])
        if ms is None:continue
        if dist is not None and not 2<=dist<=400:dist=None
        rows.append(dict(station_id=st,user_id=user,session_id=session,set_index=set_index if state=="RUN" else None,
                         exercise=ex,state=state,device_ms=int(ms),boot=boot,distance=dist,source=source))
    if source in ("bench","sensor"):db.add_samples(rows)
    global _prune_counter
    _prune_counter+=1
    if _prune_counter%500==0:db.prune_samples()
    return {"stored":None,"commands":planner.device_commands(st,user,boot) if d.get("station_id") is not None else [],"note":""}

def handle_set(d,source):
    if d.get("valid") is not True:
        return {"stored":False,"commands":[],"note":"invalid measurement - not saved"}
    stored=db.insert(d,source);note="saved" if stored else "duplicate ignored"
    if stored and d.get("station_id") is not None:
        try:   # a planning problem must never lose or block a recorded set
            row=db.find_set({**d,"user_id":db.user_by_uid(d["rfid_uid"])["user_id"] if d.get("rfid_uid") else d["user_id"]},source)
            plan=planner.on_set(row)
            if plan:note+=" · plan: "+plan
        except Exception as e:note+=f" · plan error: {e}"
    return {"stored":stored,"commands":[],"note":note}

def handle_rfid(d):
    st=_station(d)
    try:uid=db.normalize_uid(d.get("uid",""))
    except ValueError:return {"stored":None,"commands":[],"note":"invalid UID ignored"}
    u=db.user_by_uid(uid)
    if st is None:   # v1 firmware: single station, old reply format
        if u is None:
            db.live_user(None,uid)
            return {"stored":None,"commands":["CARD UNKNOWN"],"note":f"unknown card {uid}. Register: python users.py add {uid} U01 \"Name\""}
        db.live_user(u["user_id"],u["rfid_uid"])
        name=oled_name(u["name"])
        return {"stored":None,"commands":[f"CARDUSER {u['user_id']}"]+([f"NAME {name}"] if name else []),"note":f"{uid} -> {u['user_id']}"}
    if u is None:
        db.live_station(st,rfid_uid=uid)
        return {"stored":None,"commands":[f"CARDUNKNOWN {st} {uid}"],"note":f"unknown card {uid} at station {st}. Register: python users.py add {uid} U03 \"Name\""}
    # The same athlete can't be active on both stations (firmware enforces it too).
    for row in db.all_live():
        if row["station_id"]!=st and row.get("user_id")==u["user_id"] and row.get("state")=="RUN" and _fresh(row):
            return {"stored":None,"commands":[],"note":f"{u['user_id']} is running a set on station {row['station_id']}"}
    name=oled_name(u["name"])
    return {"stored":None,"commands":[f"CARD {st} {uid} {u['user_id']}"+(f" {name}" if name else "")],"note":f"{uid} -> {u['user_id']} (station {st})"}

def _fresh(row,seconds=5):
    import datetime
    try:t=datetime.datetime.fromisoformat(row["updated_at"])
    except (TypeError,ValueError):return False
    return (datetime.datetime.now(datetime.timezone.utc)-t).total_seconds()<seconds

def handle_event(d,channel):
    st=_station(d)
    if st and d.get("event")=="user" and _SAFE.fullmatch(str(d.get("user_id",""))):
        db.live_station(st,user_id=d["user_id"],rfid_uid=d.get("rfid_uid") or None,session_id=d.get("session_id"),channel=channel)
        planner.station_user_changed(st,d["user_id"])
    return {"stored":None,"commands":[],"note":""}

def process(d,source,channel="usb"):
    if source not in ("bench","sensor"):raise ValueError("Ingest source must be bench or sensor")
    if not isinstance(d,dict):raise ValueError("Message must be a JSON object")
    t=d.get("type")
    if t=="batch":
        out={"stored":None,"commands":[],"note":"","results":[]}
        msgs=d.get("messages")
        if not isinstance(msgs,list) or len(msgs)>40:raise ValueError("Invalid batch")
        for m in msgs:
            try:r=process(m,source,channel)
            except (ValueError,KeyError,TypeError) as e:r={"stored":None,"commands":[],"note":f"rejected: {e}"}
            out["commands"]+=r["commands"];out["results"].append({"type":m.get("type") if isinstance(m,dict) else None,"stored":r["stored"],"note":r["note"]})
        return out
    if t=="live":return handle_live(d,source,channel)
    if t=="set":return handle_set(d,source)
    if t=="rfid":return handle_rfid(d)
    if t=="event":return handle_event(d,channel)
    if t in ("offer_ack","offer_reply","target_applied","offer_cancelled"):
        boot=str(d.get("boot") or "0000")
        if not re.fullmatch(r"[0-9A-Fa-f]{1,8}",boot):raise ValueError("Invalid boot id")
        return {"stored":None,"commands":[],"note":planner.device_message(d,boot)}
    if t=="hello":
        return {"stored":None,"commands":[],"note":f"firmware {d.get('fw')} boot {d.get('boot')} stations {d.get('stations')}"}
    return {"stored":None,"commands":[],"note":""}
