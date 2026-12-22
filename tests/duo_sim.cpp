// climbtrack_duo.ino'nun tamamini bilgisayarda (taklit Arduino dosyalariyla) derler ve calistirir.
// Iki taklit HC-SR04 (kesme ile), taklit joystick ve taklit RFID karti ile:
//  - iki istasyona iki farkli kart atanmasi, ayni kullanicinin iki istasyonda olamamasi
//  - iki istasyonun AYNI ANDA olcmesi (sinav + plank), birinin menusu acikken digerinin saymaya devam etmesi
//  - sirali tetikleme (ayni anda iki sensor tetiklenmez), gecersiz olcumun tekrar sayilmamasi
//  - set JSON'larinin dogru istasyon/kullaniciya yazilmasi, gercek dinlenme olcumu, sensor kopmasi
// ESP32 derleyicisinin ve gercek donanimin yerini TUTMAZ.
// g++ -std=c++17 -Itests/stub -Ifirmware/climbtrack_duo tests/duo_sim.cpp -o duo_sim && ./duo_sim
#include <cassert>
#include <iostream>
#include <map>
#include "Arduino.h"
#include "Wire.h"
#include "config.h"
uint32_t g_ms=0; std::vector<ToneEv> g_tones; SerialT Serial; WireT Wire;
static int joyX=2048, joyY=2048, joySw=HIGH;
static std::map<int,float> dist={{22,50},{12,50}};   // echo pini -> taklit mesafe (cm), -1 = yanki yok
static std::map<int,int> trigOf={{23,22},{2,12}};   // trig pini -> echo pini
static std::map<int,uint32_t> lastTrig; static int trigHigh=-1; static int overlap=0;
static int echoLevel[64];
int (*g_analogRead)(int)=[](int p)->int{return p==36?joyX:p==39?joyY:2048;};
int (*g_digitalRead)(int)=[](int p)->int{return p==14?joySw:(p>=0&&p<64?echoLevel[p]:HIGH);};
unsigned long (*g_pulseIn)(int)=nullptr;
// TRIG dusen kenarinda yankiyi "uret": ISR'yi yukselen ve dusen kenar icin cagir.
static void onWrite(int pin,int v){
  if(!trigOf.count(pin))return;
  if(v==HIGH){ if(trigHigh>=0&&trigHigh!=pin)++overlap; trigHigh=pin; return; }
  if(trigHigh!=pin)return; trigHigh=-1;
  // ayni yuvada iki sensor tetiklenmemeli: iki farkli sensorun tetikleri arasinda >= SENSOR_SLOT_MS
  for(auto& [p,t]:lastTrig) if(p!=pin&&g_ms-t<SENSOR_SLOT_MS) ++overlap;
  lastTrig[pin]=g_ms;
  int e=trigOf[pin]; float d=dist[e]; if(d<0)return;     // yanki yok: echo hic yukselmez
  uint32_t w=(uint32_t)(d*2/0.0343f);
  g_usOverride=g_ms*1000+500; echoLevel[e]=HIGH; g_isr[e]();
  g_usOverride=g_ms*1000+500+w; echoLevel[e]=LOW; g_isr[e]();
  g_usOverride=-1;
}
static int initHook=(g_onDigitalWrite=onWrite,0);
#include "../firmware/climbtrack_duo/climbtrack_duo.ino"

static void run(uint32_t ms){uint32_t end=g_ms+ms;while(g_ms<end){g_ms+=5;loop();}}
static void tap(int&axis,int v){axis=v;run(60);axis=2048;run(60);}
static void press(){joySw=LOW;run(80);joySw=HIGH;run(80);}
static void cmd(const char*s){Serial.in.push_back(s);run(20);}
static void card(const char* uid){MFRC522::g_card()=uid;run(300);}
static bool saw(const std::string&s,size_t from=0){return Serial.out.find(s,from)!=std::string::npos;}
static std::string lastOf(const char* type,int station,size_t from=0){
  std::string key=std::string("{\"type\":\"")+type+"\",\"station_id\":"+std::to_string(station)+",";
  size_t p=Serial.out.rfind(key); if(p==std::string::npos||p<from)return "";
  return Serial.out.substr(p,Serial.out.find('\n',p)-p);
}
static float num(const std::string& j,const char* k){size_t p=j.find(std::string("\"")+k+"\":");assert(p!=std::string::npos);return atof(j.c_str()+p+strlen(k)+3);}
static bool has(const std::string& j,const char* s){return j.find(s)!=std::string::npos;}
// Istasyon 1'de sinav tekrari (32 ust / 18 alt): ust -> 17 cm -> ust, adim adim
static void pushRep(int depth=17){for(int d=33;d>=depth;d-=3){dist[22]=d;run(90);}dist[22]=depth;run(170);for(int d=depth;d<=33;d+=3){dist[22]=d;run(90);}dist[22]=34;run(250);}

int main(){
  setvbuf(stdout,nullptr,_IONBF,0);
  setup(); run(300);
  assert(saw("\"type\":\"hello\"")&&saw("\"stations\":2"));
  assert(ui.scr==SCR_WELCOME);
  // ---- 1) Kartlar: 1. kart -> IST1 (single), 2. kart -> IST2 (otomatik VS/split) ----
  card("62685B51");                                         // arkadasin kartlari (config.h KNOWN_CARDS)
  assert(!strcmp(st[0].user,"U01") && !strcmp(st[0].uid,"62685B51"));
  assert(ui.scr==SCR_SINGLE_MENU);
  card("E0544558"); assert(!strcmp(st[1].user,"U02"));
  assert(ui.scr==SCR_COMP_MENU);
  assert(strcmp(st[0].session,st[1].session)!=0);           // ayri seanslar
  // iki kullanici doluyken ucuncu kart reddedilir
  card("A1B2C3D4"); assert(ui.scr==SCR_COMP_MENU && !strcmp(st[1].user,"U02"));
  // IST2 logout -> tek kullanici menusune doner; bilinmeyen kart PC'ye sorulur
  cmd("S2 LOGOUT"); assert(ui.scr==SCR_SINGLE_MENU);
  card("A1B2C3D4"); assert(saw("{\"type\":\"rfid\",\"station_id\":2,\"uid\":\"A1B2C3D4\"}"));
  cmd("CARD 2 A1B2C3D4 U07 Ayse Y"); assert(!strcmp(st[1].user,"U07") && !strcmp(st[1].name,"Ayse Y"));
  assert(ui.scr==SCR_COMP_MENU);
  cmd("S2 LOGOUT"); card("E0544558"); assert(!strcmp(st[1].user,"U02"));       // geri U02
  // ---- 2) Ayarlar: istasyon onekli komutlar ----
  cmd("S1 EX pushup"); cmd("S1 TARGET 3"); cmd("S2 EX plank"); cmd("S2 CAL 12 45"); cmd("S2 TARGET 4");
  assert(st[0].ex==EX_PUSHUP && st[1].ex==EX_PLANK && st[1].cal[EX_PLANK].b==45 && st[0].target[EX_PUSHUP]==3);
  cmd("S2 CAL 45 12"); assert(saw("\"cmd\":\"CAL\",\"ok\":false"));   // plank bandi min<max olmali
  // ---- 3) Iki istasyon ayni anda ----
  dist[22]=34; dist[12]=80;
  size_t m0=Serial.out.size();
  cmd("S1 START"); cmd("S2 START");
  assert(st[0].running()&&st[1].running());
  run(400); assert(st[0].motion.armed);
  // ayni kullanici iki istasyonda olamaz: U01 kartini IST2'ye okut (IST2 calisiyor -> reddedilir)
  card("62685B51"); assert(!strcmp(st[1].user,"U02"));
  dist[12]=30;                                              // IST2 plank pozisyonu
  pushRep(); pushRep();
  assert(st[0].motion.full==2 && st[1].motion.holding);
  // Popup (Finish/Cancel) acikken IST1 saymaya devam eder
  press(); assert(ui.scr==SCR_WORK_POPUP);
  tap(joyY,0); tap(joyY,4095);                              // popup icinde gezin
  pushRep();
  assert(st[0].motion.full==3 && ui.scr==SCR_WORK_POPUP);
  // yarim tekrar ve gecersiz olcum
  pushRep(25); assert(st[0].motion.half==1 && st[0].motion.full==3);
  dist[22]=-1; run(300); dist[22]=5; run(85); dist[22]=34; run(500);   // yanki yok + tek parazit
  assert(st[0].motion.full==3);
  run(1500);
  // IST2: kopma ve yeniden pozisyon
  dist[12]=80; run(500); dist[12]=31; run(2000);
  // ---- 4) Canli mesajlar istasyona ozel ----
  std::string l1=lastOf("live",1,m0), l2=lastOf("live",2,m0);
  std::cout<<"LIVE1: "<<l1<<"\nLIVE2: "<<l2<<"\n";
  assert(has(l1,"\"user_id\":\"U01\"")&&has(l1,"\"exercise\":\"pushup\"")&&has(l1,"\"state\":\"RUN\"")&&num(l1,"repetition_count")==3);
  assert(has(l2,"\"user_id\":\"U02\"")&&has(l2,"\"exercise\":\"plank\"")&&has(l2,"\"in_position\":true"));
  assert(has(l1,"\"samples\":[[")&&has(l1,"\"cal\":[32.0,18.0]"));
  // hicbir IST1 canli mesajinda U02 yok, IST2'de U01 yok
  for(size_t p=Serial.out.find("{\"type\":\"live\"",m0);p!=std::string::npos;p=Serial.out.find("{\"type\":\"live\"",p+1)){
    std::string j=Serial.out.substr(p,Serial.out.find('\n',p)-p);
    if(has(j,"\"station_id\":1,"))assert(!has(j,"\"U02\"")); else assert(!has(j,"\"U01\""));
  }
  // ---- 5) STOP: IST1 seri komut, IST2 seri komut ----
  cmd("S1 STOP");
  std::string s1=lastOf("set",1); std::cout<<"SET1: "<<s1<<"\n";
  assert(has(s1,"\"user_id\":\"U01\"")&&has(s1,"\"rfid_uid\":\"62685B51\"")&&has(s1,"\"exercise\":\"pushup\"")&&num(s1,"actual")==3&&has(s1,"\"valid\":true"));
  assert(num(s1,"full_reps")==3&&num(s1,"half_reps")==1&&num(s1,"rom_mean_cm")>8&&num(s1,"tempo_rpm")>0&&has(s1,"\"reps\":[["));
  assert(st[1].running());                                  // IST1'in STOP'u IST2'yi etkilemez
  cmd("S2 STOP");
  std::string s2=lastOf("set",2); std::cout<<"SET2: "<<s2<<"\n";
  assert(has(s2,"\"user_id\":\"U02\"")&&has(s2,"\"exercise\":\"plank\"")&&has(s2,"\"valid\":true"));
  float longest=num(s2,"actual");
  assert(longest>6&&longest<10&&num(s2,"hold_breaks")==1&&num(s2,"hold_total_s")>longest+1.5);   // ilk tutus en uzun; kopmadan sonra ikinci tutus
  // ---- 5b) CANCEL: set JSON'u uretmez, setIndex artmaz ----
  size_t mc=Serial.out.size();
  cmd("S1 START"); assert(st[0].running());
  press(); assert(ui.scr==SCR_WORK_POPUP);
  tap(joyY,4095); assert(ui.pRow==PR_CANCEL);
  press(); assert(!st[0].running() && ui.scr==SCR_COMP_MENU);
  assert(Serial.out.find("\"type\":\"set\"",mc)==std::string::npos);
  assert(saw("\"event\":\"cancel\"",mc));
  assert(st[0].setIndex==2);
  // ---- 6) Gercek dinlenme: IST1 STOP -> 20 sn -> START ----
  run(20000); cmd("S1 START");
  std::string ev=Serial.out.substr(Serial.out.rfind("\"event\":\"start\""));
  assert(has(ev,"\"rest_measured\":true")); float r=num(ev,"rest_before_s"); assert(r>20&&r<23);
  // IST1 set suruyor: kart okutma reddedilir
  card("62685B51");
  assert(!strcmp(st[1].user,"U02"));
  // ---- 7) Sensor kopmasi: IST1 yanki yok -> canli mesajda sensor_ok=false, distance=null; set gecersiz ----
  dist[22]=-1; run(2500);
  std::string l=lastOf("live",1); assert(has(l,"\"sensor_ok\":false")&&has(l,"\"distance\":null"));
  cmd("S1 STOP"); assert(has(lastOf("set",1),"\"valid\":false"));
  assert(has(lastOf("set",1),"\"set_index\":2"));
  // ---- 8) Sirali tetikleme: iki sensor hic ayni yuvada tetiklenmedi ----
  assert(overlap==0);
  std::cout<<"OLED: "<<ui.screen<<"\n";
  std::cout<<"\nDuo firmware simulation passed (2 istasyon, kart atama, es zamanli olcum, menu bagimsizligi, set JSON, dinlenme, sensor kopmasi, sirali tetikleme)\n";
}
