"""RFID card & account registry: map RC522 card UIDs and login passwords to ClimbTrack users.
python users.py add A1B2C3D4 U01 "Ayse" [--password PASS]   # card -> user (+ optional name/password)
python users.py passwd U01 NEWPASS [--role athlete|coach] [--name NAME]
python users.py list
python users.py remove A1B2C3D4
python users.py seed-team                 # coach account + the two team cards (62 68 5B 51, E0 54 45 58)
The UID is printed by the USB bridge when a card is scanned ("RFID UID=...")."""
import argparse
import db
p=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
sub=p.add_subparsers(dest="cmd",required=True)
a_add=sub.add_parser("add");a_add.add_argument("uid");a_add.add_argument("user_id");a_add.add_argument("name",nargs="?");a_add.add_argument("--password")
a_pw=sub.add_parser("passwd");a_pw.add_argument("user_id");a_pw.add_argument("password");a_pw.add_argument("--role",choices=["coach","athlete"]);a_pw.add_argument("--name")
sub.add_parser("list");sub.add_parser("seed-team")
a_rm=sub.add_parser("remove");a_rm.add_argument("uid")
a=p.parse_args();db.init()
try:
    if a.cmd=="add":
        u=db.register_card(a.uid,a.user_id,a.name,password=a.password);print(f"Kart {u['rfid_uid']} -> {u['user_id']} ({u['name'] or 'isimsiz'})")
    elif a.cmd=="passwd":
        u=db.set_account(a.user_id,password=a.password,role=a.role,name=a.name);print(f"Hesap güncellendi: {u['user_id']} ({u['role']}, {u['name'] or 'isimsiz'})")
    elif a.cmd=="seed-team":
        db.ensure_default_coach()
        # Same cards as firmware/climbtrack_duo/config.h KNOWN_CARDS (from the teammate's sketch). Rename freely.
        for uid,uidn,name in (("62685B51","U01","User 1"),("E0544558","U02","User 2")):
            if db.user_by_uid(uid) is None:u=db.register_card(uid,uidn,name);print(f"Kart {u['rfid_uid']} -> {u['user_id']} ({u['name']})")
            else:print(f"Kart {uid} zaten kayitli -> {db.user_by_uid(uid)['user_id']}")
            db.ensure_athlete_password(uidn,"1234")
        print("Giriş: Antrenör coach / coach123 · Sporcular U01, U02 / 1234")
    elif a.cmd=="remove":
        print("Kart kaldırıldı" if db.unregister_card(a.uid) else "Kart kayıtlı değildi")
    else:
        rows=db.users()
        if not rows:print("Kayıtlı kullanıcı yok.")
        for u in rows:print(f"{u['user_id']:<8} {u['name'] or '-':<20} {u['rfid_uid'] or '(kart yok)':<22} {u['sets']} gerçek/masaüstü set")
except ValueError as e:raise SystemExit(f"Hata: {e}")
