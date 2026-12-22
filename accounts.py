"""Web login accounts (coach / athlete).
python accounts.py setup                      # first run: coach "antrenor" + one athlete account per known user, random passwords
python accounts.py setup --demo-athlete P00   # also an account for the synthetic athlete P00 (AI plan demo)
python accounts.py add-coach hoca             # asks for a password
python accounts.py add-athlete ayse U01       # the account sees ONLY U01
python accounts.py list
python accounts.py remove ayse
Running add-* again for the same name resets the password. Passwords are stored only as salted scrypt hashes."""
import argparse,getpass,secrets
import db,auth
p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
sub=p.add_subparsers(dest="cmd",required=True)
x=sub.add_parser("setup");x.add_argument("--demo-athlete",metavar="P00",help="also create an account for one SYNTHETIC athlete (AI plan demo)")
sub.add_parser("list")
x=sub.add_parser("add-coach");x.add_argument("username")
x=sub.add_parser("add-athlete");x.add_argument("username");x.add_argument("user_id")
x=sub.add_parser("remove");x.add_argument("username")
a=p.parse_args();db.init()
def ask():
    pw=getpass.getpass(f"Parola (en az {auth.MIN_PASSWORD} karakter): ")
    if pw!=getpass.getpass("Parola (tekrar): "):raise SystemExit("Parolalar aynı değil.")
    return pw
try:
    if a.cmd=="setup":
        have=auth.accounts();linked={r["user_id"] for r in have};names={r["username"] for r in have};made=[]
        def make(name,role,uid=None):
            if name in names:return
            pw=secrets.token_urlsafe(9);auth.set_account(name,pw,role,uid);made.append((name,pw,role,uid or "-"))
        if not any(r["role"]=="coach" for r in have):make("antrenor","coach")
        for u in db.users():
            if u["user_id"] not in linked and len(u["user_id"])>=3:make(u["user_id"].lower(),"athlete",u["user_id"])
        if a.demo_athlete and a.demo_athlete not in linked:make(a.demo_athlete.lower(),"athlete",a.demo_athlete)
        if not made:print("Yeni hesap gerekmedi. Liste: python accounts.py list")
        else:
            print("Bu parolalar bir daha gösterilmez, not alın:")
            for m in made:print(f"  kullanıcı: {m[0]:<12} parola: {m[1]:<14} rol: {m[2]:<8} sporcu: {m[3]}")
    elif a.cmd=="add-coach":print("Kaydedildi:",auth.set_account(a.username,ask(),"coach"))
    elif a.cmd=="add-athlete":print("Kaydedildi:",auth.set_account(a.username,ask(),"athlete",a.user_id))
    elif a.cmd=="remove":print("Silindi" if auth.remove(a.username) else "Hesap yok")
    else:
        for r in auth.accounts():print(f"{r['username']:<16} {r['role']:<8} {r['user_id'] or '-':<8} {r['name'] or ''}")
except ValueError as e:raise SystemExit(f"Hata: {e}")
