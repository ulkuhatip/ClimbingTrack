"""DONANIMSIZ DEMO: sanal ESP32 (iki istasyon) — gerçek ölçüm DEĞİLDİR.

ESP32 firmware'inin gönderdiği JSON satırlarını (rfid, event user/logout, live, set) üretir ve USB köprüsünün kullandığı
ingest.process() yolundan geçirir; sunucunun yanıt komutlarını (CARD, PROG) sanal cihaz uygular. Böylece RFID girişi,
koçun programının cihaza inmesi, iki sporcunun paralel set takibi, çıkışta kayıt ve AI önerisi donanım olmadan gösterilir.

Kayıtlar YALNIZCA ayrı bir veritabanı dosyasına yazılır (gerçek data/climbtrack.sqlite reddedilir):
  PowerShell:  $env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"
  1. terminal: python app.py --demo          (aynı CLIMBTRACK_DB ile: hesaplar + örnek geçmiş + başlangıç programı)
  2. terminal: python demo_cihaz.py          (aynı CLIMBTRACK_DB ile)
  Panel: http://127.0.0.1:8000 · Coach / 123

Akış: User 1 (İst.1, şınav 3 set, hedefi aşar) ve User 2 (İst.2, plank 3 set, son seti hedefin altında) aynı anda çalışır;
ikisi de kartını tekrar okutup çıkar -> antrenman kaydı + AI önerisi. Betik, koçun panelde öneriyi onaylamasını bekler,
sonra User 1 yeniden kart okutur ve onaylanan program PROG komutuyla sanal cihaza iner.
  --onayla     koç onayını betik verir (gözetimsiz deneme için)
  --hizli      dinlenmeleri 5 sn'ye kısaltır (varsayılan 12 sn; panelde plan değeri gösterilir)
Dinlenme süreleri demo için kısaltılır; setler gerçek zamanlı akar (panelde 3D figür bu mesafe verisiyle hareket eder)."""
import argparse,math,os,re,secrets,sys,time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent))
import db,ingest,planner

MAIN_DB=(Path(db.ROOT)/"data"/"climbtrack.sqlite").resolve()
TICK=0.2                     # firmware live message period (s)
SAMPLE_MS=80                 # firmware sample period
REST_DEMO=12.0
CAL={"pushup":[32,18],"squat":[60,35],"plank":[12,45],"hang":[10,40]}
PROG_RE=re.compile(r"PROG ([12]) (\S+) (\d+)((?: \w+:\d+:[\d.]+:[\d.]+)+)")

def log(st,text):print(time.strftime("%H:%M:%S"),f"[İst.{st}]" if st else "[demo]",text,flush=True)

class VirtualStation:
    """One station of the virtual ESP32: same messages and state names as firmware/climbtrack_duo."""
    def __init__(s,dev,st):
        s.dev=dev;s.st=st;s.reset()
    def reset(s):
        s.user=None;s.name=None;s.uid=None;s.session=None;s.prog=0;s.plan={};s.done={}
        s.ex="pushup";s.state="IDLE";s.set_index=0;s.reps=0;s.half=0;s.hold=0.0;s.longest=0.0;s.run_t0=None
        s.rest_t0=None;s.rest_plan=None;s.last_rest=0.0;s.dist=30.0;s.target=None;s.breaks=0
    # --- messages to the server; commands it answers are applied like the firmware does ---
    def send(s,msg):
        r=ingest.process(msg,"bench","usb")
        for c in r.get("commands",[]):s.command(c)
        if r.get("note") and msg.get("type")!="live":log(s.st,"sunucu: "+r["note"])
        return r
    def command(s,c):
        p=c.split()
        if p[0]=="CARD" and int(p[1])==s.st:
            s.user=p[3];s.name=" ".join(p[4:]) or p[3];log(s.st,f"kart tanındı: {s.name}")
        elif p[0]=="PROG":
            m=PROG_RE.fullmatch(c)
            if not m or int(m[1])!=s.st or m[2]!=s.user:return
            s.prog=int(m[3]);s.plan={}
            for it in m[4].split():
                ex,n,t,r=it.split(":");s.plan[ex]=(int(n),float(t),float(r))
            log(s.st,f"PROG {s.prog} alındı (OLED HEDEF listesi): "+", ".join(f"{planner.EXN[e]} {n}x{t:g} dinl.{r:g}sn" for e,(n,t,r) in s.plan.items()))
    def card(s,uid):
        s.uid=uid;s.send({"type":"rfid","station_id":s.st,"uid":uid})
        if not s.user:raise SystemExit(f"Kart {uid} kayıtlı değil: önce python app.py --demo çalıştırın (aynı CLIMBTRACK_DB)")
        s.dev.sessions+=1;s.session=f"S{s.st}-{s.dev.boot}-{s.dev.sessions:02d}"
        s.send({"type":"event","station_id":s.st,"event":"user","user_id":s.user,"rfid_uid":uid,"session_id":s.session})
    def logout(s):
        n=sum(s.done.values())
        s.send({"type":"event","station_id":s.st,"event":"logout","user_id":s.user,"session_id":s.session,"sets":n})
        log(s.st,f"{s.name} kartını tekrar okuttu: antrenman bitti ({n} set)");s.reset()
    def live(s,now_ms,samples):
        on=s.user is not None
        n,t,_=s.plan.get(s.ex,(0,None,None))
        msg={"type":"live","station_id":s.st,"seq":s.dev.next_seq(),"ms":now_ms,"boot":s.dev.boot,"user_id":s.user,"rfid_uid":s.uid or "",
             "name":s.name or "","exercise":s.ex,"session_id":s.session,"set_index":s.set_index or None,"state":s.state,"armed":s.state=="RUN",
             "repetition_count":s.reps,"half_reps":s.half,"target":(s.target if s.state=="RUN" else t) if on else None,
             "elapsed_time":round(now_ms/1000-s.run_t0,1) if s.state=="RUN" else None,
             "rest_time":round(now_ms/1000-s.rest_t0,1) if s.state=="REST" else None,"rest_plan":s.rest_plan,
             "hold_time":round(s.hold,1) if s.ex in ("plank","hang") and s.state=="RUN" else None,"hold_longest":round(s.longest,1),
             "in_position":s.ex in ("plank","hang") and CAL[s.ex][0]<=s.dist<=CAL[s.ex][1],"distance":round(s.dist,1),"sensor_ok":True,
             "cal":CAL[s.ex],"samples":samples}
        if on:msg.update(prog=s.prog,set_no=min(s.done.get(s.ex,0)+1,n) if n else 0,set_total=n)
        s.send(msg)

class VirtualDevice:
    def __init__(s):
        s.boot=secrets.token_hex(2).upper();s.seq=0;s.sessions=0;s.ms=0;s.t0=time.time()
        s.st={1:VirtualStation(s,1),2:VirtualStation(s,2)}
        s.dist_fn={1:lambda t:30.0,2:lambda t:30.0}
    def next_seq(s):s.seq+=1;return s.seq
    def tick(s):
        """Advance one live period in real time: sample both sensors every 80 ms, send one live message per station."""
        time.sleep(max(0,s.t0+(s.ms+TICK*1000)/1000-time.time()))
        start=s.ms;s.ms+=int(TICK*1000)
        for k,v in s.st.items():
            smp=[[m,round(s.dist_fn[k](m/1000),1)] for m in range(start-start%SAMPLE_MS+SAMPLE_MS,s.ms+1,SAMPLE_MS)]
            if smp:v.dist=smp[-1][1]
            v.live(s.ms,smp)

def wait(dev,st,secs):
    end=dev.ms/1000+secs
    while dev.ms/1000<end:yield

def rep_set(dev,s,ex,reps,half_at=None,period=2.1):
    """A push-up/squat set: cos wave between the calibration points, reps counted at the bottom; SW ends it (after the target)."""
    a,b=CAL[ex];t0=dev.ms/1000;s.state="RUN";s.ex=ex;s.set_index+=1;s.reps=0;s.half=0;s.run_t0=t0
    n,tgt,rest=s.plan[ex];s.target=tgt;s.rest_plan=None
    def d(t):
        x=t-t0
        if x<1.0:return a
        k=(x-1.0)/period
        depth=0.45 if half_at is not None and int(k)==half_at else 1.0
        return a+(b-a)*depth*(1-math.cos(2*math.pi*k))/2
    dev.dist_fn[s.st]=d
    log(s.st,f"{s.name}: {planner.EXN[ex]} SET {s.done.get(ex,0)+1}/{n} başladı · hedef {tgt:g}")
    total=reps+(1 if half_at is not None else 0)
    while True:
        x=dev.ms/1000-t0-1.0
        k=int(x/period) if x>0 else 0
        s.reps=min(reps,k-(1 if half_at is not None and k>half_at else 0));s.half=1 if half_at is not None and k>half_at else 0
        if k>=total:break
        yield
    yield from wait(dev,s.st,0.8)          # athlete keeps the top position, then presses SW
    finish(dev,s,ex,float(s.reps),{"full_reps":s.reps,"half_reps":s.half,"rep_time_mean_s":period,"tempo_rpm":round(60/period,1),
                                     "rom_mean_cm":abs(a-b),"consistency":88 if not s.half else 79})

def hold_set(dev,s,ex,secs,break_at=None):
    """A plank/hang set: inside the band, optional short break out of position; SW ends it."""
    a,b=CAL[ex];t0=dev.ms/1000;s.state="RUN";s.ex=ex;s.set_index+=1;s.hold=0.0;s.longest=0.0;s.run_t0=t0;s.breaks=0
    n,tgt,rest=s.plan[ex];s.target=tgt;s.rest_plan=None
    def d(t):
        x=t-t0
        if break_at is not None and break_at<=x<break_at+1.5:return b+25
        return (a+b)/2+1.2*math.sin(x*1.7)
    dev.dist_fn[s.st]=d
    log(s.st,f"{s.name}: {planner.EXN[ex]} SET {s.done.get(ex,0)+1}/{n} başladı · hedef {tgt:g} sn")
    last=dev.ms/1000;inpos=True
    while dev.ms/1000-t0<secs:
        now=dev.ms/1000;ok=a<=d(now)<=b
        if ok:s.hold+=now-last;s.longest=max(s.longest,s.hold)
        elif inpos:s.breaks+=1;s.hold=0.0
        inpos=ok;last=now;yield
    finish(dev,s,ex,round(s.longest,1),{"hold_longest_s":round(s.longest,1),"hold_total_s":round(secs-(1.5 if break_at is not None else 0),1),"hold_breaks":s.breaks})

def finish(dev,s,ex,actual,metrics):
    n,tgt,rest=s.plan[ex]
    s.send({"type":"set","station_id":s.st,"user_id":s.user,"rfid_uid":s.uid,"session_id":s.session,"set_index":s.set_index,"exercise":ex,
            "target":tgt,"actual":actual,"rest_before_s":s.last_rest,"rest_measured":s.set_index>1,"valid":True,"metrics":metrics})
    s.done[ex]=s.done.get(ex,0)+1
    log(s.st,f"SW: set kaydedildi · {actual:g}/{tgt:g}"+(" (hedef aşıldı)" if actual>tgt else "")+f" · {planner.EXN[ex]} {s.done[ex]}/{n}")
    s.state="REST";s.rest_t0=dev.ms/1000;s.rest_plan=rest;a=CAL[ex][0];dev.dist_fn[s.st]=lambda t:float(a+8)
    s.reps=0;s.half=0;s.hold=0.0

def rest(dev,s,secs):
    yield from wait(dev,s.st,secs)
    s.last_rest=round(dev.ms/1000-s.rest_t0,1);s.state="IDLE"

def athlete1(dev,s,rest_s):
    yield from wait(dev,1,0.4);s.card("62685B51")
    yield from wait(dev,1,1.5)                                   # PROG arrives with the first live replies
    n,tgt,_=s.plan["pushup"];tgt=int(tgt)
    extra=[2,1,1]+[0]*max(0,n-3)                                 # User 1 goes past the target: the set does not end there
    for k in range(n):
        yield from rep_set(dev,s,"pushup",tgt+extra[k],half_at=3 if k==1 else None)
        if k<n-1:yield from rest(dev,s,rest_s)
    yield from wait(dev,1,2);s.logout()

def athlete2(dev,s,rest_s):
    yield from wait(dev,2,3.5);s.card("E0544558")
    yield from wait(dev,2,1.5)
    s.ex="plank";n,tgt,_=s.plan["plank"]
    for k in range(n):
        yield from hold_set(dev,s,"plank",tgt+3 if k<n-1 else max(5,tgt-4),break_at=6 if k==1 else None)
        if k<n-1:yield from rest(dev,s,rest_s)
    yield from wait(dev,2,2);s.logout()

def run(dev,scripts):
    gens=dict(scripts)
    while gens:
        dev.tick()
        for k in list(gens):
            try:next(gens[k])
            except StopIteration:del gens[k]

def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--onayla",action="store_true",help="AI önerisini koç yerine betik onaylar");ap.add_argument("--hizli",action="store_true")
    ap.add_argument("--bekle",type=float,default=900,help="koç onayı için en fazla bekleme (sn)")
    a=ap.parse_args()
    if not os.environ.get("CLIMBTRACK_DB") or Path(os.environ["CLIMBTRACK_DB"]).resolve()==MAIN_DB:
        raise SystemExit('Önce ayrı bir demo veritabanı seçin (gerçek kayıtlar karışmasın):\n  PowerShell: $env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"\n'
                         '  sonra aynı terminalde/ayrı terminalde: python app.py --demo  ve  python demo_cihaz.py')
    db.init()
    if db.meta_get("demo_seed") is None:raise SystemExit("Demo hesapları yok: önce aynı CLIMBTRACK_DB ile python app.py --demo çalıştırın.")
    rest_s=5.0 if a.hizli else REST_DEMO
    dev=VirtualDevice()
    log(0,f"SANAL CİHAZ (simülasyon, ölçüm değil) · boot {dev.boot} · veritabanı {db.DB}")
    log(0,"1) İki sporcu aynı anda: User 1 İst.1 şınav, User 2 İst.2 plank. Panel: Canlı Antrenman")
    run(dev,{1:athlete1(dev,dev.st[1],rest_s),2:athlete2(dev,dev.st[2],rest_s)})
    v=planner.coach_view("U01");prop=v["proposal"];old=(v["active"] or {}).get("id")
    if not prop:raise SystemExit("AI önerisi oluşmadı (beklenmeyen durum)")
    log(0,"2) Çıkışta AI önerisi hazırlandı: "+(prop.get("summary") or ""))
    for ex,b in prop["basis"]["exercises"].items():
        if b.get("evidence",{}).get("sets_done"):log(0,f"   {planner.EXN[ex]}: {b['reason']}")
    if a.onayla:
        planner.approve(prop["id"],prop["prescription"],"coach");log(0,"   --onayla: öneri betik tarafından onaylandı")
    else:
        log(0,"   Panel → Antrenman Programları → User 1: öneriyi inceleyip 'Onayla ve gönder'e basın. Bekleniyor...")
        t=time.time()
        while time.time()-t<a.bekle:
            run(dev,{0:wait(dev,0,1.0)})                         # idle stations keep reporting (passive in the panel)
            if planner.active_coach_program("U01") not in (None,old):break
        else:raise SystemExit("Koç onayı gelmedi; betik durdu. Öneri panelde beklemeye devam eder.")
    new=planner.active_coach_program("U01");log(0,f"3) Onaylanan program {new}: User 1 kartını tekrar okutuyor")
    def again(dev,s):
        s.card("62685B51")
        yield from wait(dev,1,3)
        if s.prog!=new:log(1,"UYARI: program cihaza inmedi")
        else:log(1,f"Program {new} cihazda · sunucu kaydı: teslim {planner.get_program(new)['delivered_at']}")
        s.logout()
    run(dev,{1:again(dev,dev.st[1])})
    run(dev,{0:wait(dev,0,1.0)})
    log(0,"Bitti. Panelde: Sporcular (yeni 'Cihaz ölçümü' antrenmanları) ve Antrenman Programları (teslim durumu).")

if __name__=="__main__":main()
