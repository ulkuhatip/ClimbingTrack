"""Web accounts and login sessions (standard library only).

Roles: coach (everything) and athlete (only the user_id linked to the account). app.py enforces the role on every request.
Passwords: scrypt with a random salt. Session cookie: random token, only its SHA-256 is stored, 12 hours.
"""
import hashlib,hmac,re,secrets,sqlite3,threading,time
import db

SESSION_S=12*3600
MIN_PASSWORD=8
_fails={};_lock=threading.Lock()      # username -> (count, time of last failure)

def _hash(password,salt):
    return hashlib.scrypt(password.encode(),salt=bytes.fromhex(salt),n=2**14,r=8,p=1,dklen=32).hex()

def check_username(name):
    name=str(name).strip().lower()
    if not re.fullmatch(r"[a-z0-9_.-]{3,32}",name):raise ValueError("Kullanıcı adı 3-32 karakter olmalı (a-z, 0-9, _ . -)")
    return name

def set_account(username,password,role,user_id=None):
    """Create an account, or replace its password/role. Existing sessions of that account end."""
    username=check_username(username)
    if role not in ("coach","athlete"):raise ValueError("Invalid role")
    if len(str(password))<MIN_PASSWORD or len(str(password))>128:raise ValueError(f"Parola en az {MIN_PASSWORD} karakter olmalı")
    if role=="athlete":user_id=db.check_user_id(user_id or "")
    elif user_id:raise ValueError("Coach accounts are not linked to an athlete")
    else:user_id=None
    salt=secrets.token_hex(16);h=_hash(str(password),salt)
    with db.connect() as c:
        if user_id:
            other=c.execute("SELECT username FROM accounts WHERE user_id=? AND username<>?",(user_id,username)).fetchone()
            if other:raise ValueError(f"{user_id} zaten '{other[0]}' hesabına bağlı")
            c.execute("INSERT OR IGNORE INTO users(user_id) VALUES(?)",(user_id,))
        c.execute("DELETE FROM web_sessions WHERE username=?",(username,))
        c.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?) ON CONFLICT(username) DO UPDATE SET role=excluded.role,user_id=excluded.user_id,salt=excluded.salt,pw_hash=excluded.pw_hash",
                  (username,role,user_id,salt,h,db.now()))
    return {"username":username,"role":role,"user_id":user_id}

def accounts():
    with db.connect() as c:
        return [dict(r) for r in c.execute("SELECT a.username,a.role,a.user_id,u.name,a.created_at FROM accounts a LEFT JOIN users u ON u.user_id=a.user_id ORDER BY a.role DESC,a.username")]

def remove(username):
    with db.connect() as c:return c.execute("DELETE FROM accounts WHERE username=?",(str(username).lower(),)).rowcount==1

def login(username,password):
    """Returns (cookie token, account) or None. Five wrong passwords lock that username for 30 s."""
    username=str(username).strip().lower()[:32];t=time.time()
    with _lock:
        n,last=_fails.get(username,(0,0))
        if n>=5 and t-last<30:raise PermissionError("Çok fazla hatalı deneme. 30 saniye bekleyin.")
    with db.connect() as c:r=c.execute("SELECT * FROM accounts WHERE username=?",(username,)).fetchone()
    h=_hash(str(password)[:128],r["salt"] if r else "00"*16)     # same work for unknown names
    if not r or not hmac.compare_digest(h,r["pw_hash"]):
        with _lock:
            if len(_fails)>1000:_fails.clear()
            _fails[username]=((n if t-last<30 else 0)+1,t)
        return None
    with _lock:_fails.pop(username,None)
    token=secrets.token_urlsafe(32)
    with db.connect() as c:
        c.execute("DELETE FROM web_sessions WHERE expires<?",(t,))
        c.execute("INSERT INTO web_sessions VALUES(?,?,?)",(hashlib.sha256(token.encode()).hexdigest(),username,t+SESSION_S))
    return token,{"username":username,"role":r["role"],"user_id":r["user_id"]}

def session(token):
    if not token:return None
    with db.connect() as c:
        r=c.execute("SELECT a.username,a.role,a.user_id FROM web_sessions s JOIN accounts a ON a.username=s.username WHERE s.token_hash=? AND s.expires>?",
                    (hashlib.sha256(token.encode()).hexdigest(),time.time())).fetchone()
        return dict(r) if r else None

def logout(token):
    if token:
        with db.connect() as c:c.execute("DELETE FROM web_sessions WHERE token_hash=?",(hashlib.sha256(token.encode()).hexdigest(),))
