// climbtrack_duo.ino'nun tamamini bilgisayarda (taklit Arduino dosyalariyla) derler ve calistirir.
// Iki taklit HC-SR04 (kesme ile), taklit joystick, taklit RFID karti ve buzzer pini ile:
//  - RFID: 1. kart -> IST1, 2. kart -> IST2 (bos istasyon), 3. kart reddedilir, bilinmeyen kart PC'ye sorulur
//  - antrenorun programi (PROG) dogru kullaniciya uygulanir, yanlis kullanici / gecersiz deger reddedilir
//  - sade OLED akisi: ANA MENU (HEDEF/CIKIS) -> egzersiz listesi -> SINAV -> SW: set baslat / SW: seti bitir
//  - iki istasyon AYNI ANDA olcer; SAG/SOL ile kullanici degistirmek diger istasyonun setini durdurmaz
//  - hedefe ulasmak seti bitirmez (fazladan tekrar), her gecerli tam tekrarda buzzer
//  - ayni kart tekrar okutulunca cikis; set suruyorsa onay (VAZGEC / KAYDETMEDEN CIK); diger istasyon etkilenmez
//  - set JSON'u dogru istasyon/kullaniciya, gercek dinlenme olcumu, sensor kopmasi, sirali tetikleme
// ESP32 derleyicisinin ve gercek donanimin yerini TUTMAZ.
// g++ -std=c++17 -Itests/stub -Ifirmware/climbtrack_duo tests/duo_sim.cpp -o duo_sim && ./duo_sim
// NOT: tests/test_duo.py bu programin JSON ciktisini (fixtures/duo_sim_output.jsonl) gercek USB koprusunden gecirir:
// istasyon basina tek gecerli set (IST1 sinav 3 tam + 1 yarim, IST2 plank 1 kopma), IST1'de bir gecersiz set beklenir.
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
static std::map<int,uint32_t> lastTrig; static int trigHigh=-1; static int overlap=0; static int buzzOn=0;
static int echoLevel[64];
int (*g_analogRead)(int)=[](int p)->int{return p==36?joyX:p==39?joyY:2048;};
int (*g_digitalRead)(int)=[](int p)->int{return p==14?joySw:(p>=0&&p<64?echoLevel[p]:HIGH);};
unsigned long (*g_pulseIn)(int)=nullptr;
// TRIG dusen kenarinda yankiyi "uret": ISR'yi yukselen ve dusen kenar icin cagir. Buzzer pini (D15=GPIO27) sayilir.
static void onWrite(int pin,int v){
  if(pin==27){ if(v==HIGH)++buzzOn; return; }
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
static void left(){tap(joyX,0);} static void right(){tap(joyX,4095);}
static void up(){tap(joyY,0);} static void down(){tap(joyY,4095);}
static void press(){joySw=LOW;run(80);joySw=HIGH;run(80);}
static void cmd(const char*s){Serial.in.push_back(s);run(20);}
static void card(const char* uid){MFRC522::g_card()=uid;run(300);}
static bool saw(const std::string&s,size_t from=0){return Serial.out.find(s,from)!=std::string::npos;}
static bool oled(const char* t){run(220);return std::string(ui.screen).find(t)!=std::string::npos;}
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
  assert(oled("KART OKUTUN"));
  // ---- 1) Kartlar: 1. kart -> IST1, 2. kart -> IST2 (bos istasyon), 3. kart reddedilir ----
  card("62685B51");                                         // arkadasin kartlari (config.h KNOWN_CARDS)
  assert(!strcmp(st[0].user,"U01") && !strcmp(st[0].uid,"62685B51") && ui.sel==0 && ui.v[0].scr==V_MAIN);
  assert(oled("HEDEF") && oled("CIKIS"));
  card("E0544558"); assert(!strcmp(st[1].user,"U02") && ui.sel==1);       // yeni giren kullanici secilir
  assert(strcmp(st[0].session,st[1].session)!=0);           // ayri seanslar
  card("A1B2C3D4"); assert(!strcmp(st[1].user,"U02") && !saw("\"uid\":\"A1B2C3D4\""));   // iki istasyon dolu
  // IST2 cikis (seri komut) -> logout olayi; bilinmeyen kart PC'ye sorulur ve bos IST2'ye atanir
  cmd("S2 LOGOUT"); assert(!st[1].hasUser() && ui.sel==0 && saw("\"event\":\"logout\",\"user_id\":\"U02\""));
  run(3100);                                                // okuyucu ayni karti 3 sn tekrar bildirmez
  card("A1B2C3D4"); assert(saw("{\"type\":\"rfid\",\"station_id\":2,\"uid\":\"A1B2C3D4\"}"));
  cmd("CARD 2 A1B2C3D4 U07 Ayse Y"); assert(!strcmp(st[1].user,"U07") && !strcmp(st[1].name,"Ayse Y"));
  cmd("S2 LOGOUT"); card("E0544558"); assert(!strcmp(st[1].user,"U02"));       // geri U02
  // ---- 2) Antrenorun programi: PROG yalnizca o istasyondaki kullaniciya ----
  cmd("PROG 1 U01 7 pushup:3:2:45 squat:3:15:90 plank:2:40:60 hang:3:12:120");
  assert(st[0].progId==7 && st[0].plan[EX_PUSHUP].sets==3 && st[0].plan[EX_PUSHUP].target==2 && st[0].plan[EX_PLANK].sets==2);
  assert(st[0].plan[EX_HANG].rest==120 && st[0].target[EX_SQUAT]==15 && saw("\"cmd\":\"PROG\",\"ok\":true"));
  assert(has(lastOf("live",1),"\"prog\":7"));
  cmd("PROG 1 U02 8 pushup:3:5:45"); assert(st[0].progId==7 && saw("\"msg\":\"user not at station\""));
  cmd("PROG 2 U02 9 pushup:9:5:45"); assert(st[1].progId==0 && st[1].plan[EX_PUSHUP].sets==3);   // 9 set: gecersiz
  // IST2 ayarlari (seri komut)
  cmd("S2 EX plank"); cmd("S2 CAL 12 45"); cmd("S2 TARGET 4");
  assert(st[1].ex==EX_PLANK && st[1].cal[EX_PLANK].b==45 && st[1].plan[EX_PLANK].target==4);
  cmd("S2 CAL 45 12"); assert(saw("\"cmd\":\"CAL\",\"ok\":false"));   // plank bandi min<max olmali
  // ---- 3) OLED akisi: U01'i sec (SOL) -> HEDEF -> SINAV -> SW: SET 1 BASLAT ----
  run(4000);                                                // giris korumasi (LOGOUT_GUARD_MS) gecsin
  left(); assert(ui.sel==0);
  press(); assert(ui.v[0].scr==V_LIST && ui.v[0].row==EX_PUSHUP && oled("SINAV") && oled("HANGBOARD"));
  press(); assert(ui.v[0].scr==V_EX && st[0].ex==EX_PUSHUP && oled("SW: SET 1 BASLAT") && oled("HEDEF 2 TEKRAR"));
  dist[22]=34; dist[12]=80;
  size_t m0=Serial.out.size();
  press(); assert(st[0].running() && oled("SW: SETI BITIR") && oled("SET 1/3"));
  cmd("S2 START"); assert(st[1].running());
  run(400); assert(st[0].motion.armed);
  dist[12]=30;                                              // IST2 plank pozisyonu
  int b0=buzzOn; pushRep(); assert(buzzOn>b0);              // gecerli tam tekrar -> buzzer
  pushRep();
  assert(st[0].motion.full==2 && st[1].motion.holding && oled("HEDEF TAMAM"));
  // Kullanici 2'yi sec (SAG): IST1 saymaya devam eder, IST1 seti durmaz
  right(); assert(ui.sel==1 && ui.v[1].scr==V_EX && oled("PLANK"));
  pushRep();
  assert(st[0].motion.full==3 && st[0].running() && st[1].running());   // hedef 2, 3 tekrar: set bitmedi (fazladan tekrar)
  left(); assert(ui.sel==0 && oled("3/2") && oled("HEDEF +1"));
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
  assert(has(l1,"\"set_no\":1,\"set_total\":3")&&has(l1,"\"prog\":7")&&num(l1,"target")==2);
  assert(has(l2,"\"user_id\":\"U02\"")&&has(l2,"\"exercise\":\"plank\"")&&has(l2,"\"in_position\":true"));
  assert(has(l1,"\"samples\":[[")&&has(l1,"\"cal\":[32.0,18.0]"));
  for(size_t p=Serial.out.find("{\"type\":\"live\"",m0);p!=std::string::npos;p=Serial.out.find("{\"type\":\"live\"",p+1)){
    std::string j=Serial.out.substr(p,Serial.out.find('\n',p)-p);
    if(has(j,"\"station_id\":1,"))assert(!has(j,"\"U02\"")); else assert(!has(j,"\"U01\""));
  }
  // ---- 5) SW: SETI BITIR (IST1, joystick) ; IST2 seri komut ----
  press();
  std::string s1=lastOf("set",1); std::cout<<"SET1: "<<s1<<"\n";
  assert(has(s1,"\"user_id\":\"U01\"")&&has(s1,"\"rfid_uid\":\"62685B51\"")&&has(s1,"\"exercise\":\"pushup\"")&&num(s1,"actual")==3&&has(s1,"\"valid\":true"));
  assert(num(s1,"target")==2&&num(s1,"full_reps")==3&&num(s1,"half_reps")==1&&num(s1,"rom_mean_cm")>8&&num(s1,"tempo_rpm")>0&&has(s1,"\"reps\":[["));
  assert(!st[0].running() && st[0].done[EX_PUSHUP]==1 && oled("SET 1/3 KAYDEDILDI") && oled("SW: SET 2 BASLAT"));
  assert(st[1].running());                                  // IST1'in seti IST2'yi etkilemez
  cmd("S2 STOP");
  std::string s2=lastOf("set",2); std::cout<<"SET2: "<<s2<<"\n";
  assert(has(s2,"\"user_id\":\"U02\"")&&has(s2,"\"exercise\":\"plank\"")&&has(s2,"\"valid\":true"));
  float longest=num(s2,"actual");
  assert(longest>6&&longest<10&&num(s2,"hold_breaks")==1&&num(s2,"hold_total_s")>longest+1.5);
  // ---- 5b) Ayni kart = cikis. Set suruyorsa onay; diger istasyon calismaya devam eder ----
  size_t mc=Serial.out.size();
  press(); assert(st[0].running() && st[0].done[EX_PUSHUP]==1);   // SET 2 basladi
  cmd("S2 START"); assert(st[1].running());
  card("62685B51"); assert(ui.v[0].scr==V_CONFIRM && st[0].running() && oled("SET DEVAM EDIYOR"));
  down(); down(); assert(ui.v[0].crow==CF_BACK); press(); assert(ui.v[0].scr==V_EX && st[0].running());   // VAZGEC
  run(3100); card("62685B51"); assert(ui.v[0].scr==V_CONFIRM);
  down(); assert(ui.v[0].crow==CF_DISCARD); press();                        // KAYDETMEDEN CIK
  assert(!st[0].hasUser() && !st[0].running() && st[1].running() && ui.sel==1);
  assert(Serial.out.find("\"type\":\"set\",\"station_id\":1",mc)==std::string::npos);   // iptal edilen set gonderilmez
  assert(saw("\"event\":\"cancel\"",mc) && saw("\"event\":\"logout\",\"user_id\":\"U01\"",mc));
  cmd("S2 CANCEL"); assert(!st[1].running() && st[1].hasUser());
  // ---- 6) Yeniden giris: yeni seans, program sifirlanir (PC yeniden gonderir); sensor kopmasi -> gecersiz set ----
  std::string oldSession=st[0].session;
  run(3100); card("62685B51"); assert(!strcmp(st[0].user,"U01") && st[0].progId==0 && st[0].session!=oldSession && st[0].done[EX_PUSHUP]==0);
  dist[22]=-1; cmd("S1 EX pushup"); cmd("S1 START"); run(2500);
  std::string l=lastOf("live",1); assert(has(l,"\"sensor_ok\":false")&&has(l,"\"distance\":null")&&has(l,"\"prog\":0"));
  cmd("S1 STOP"); assert(has(lastOf("set",1),"\"valid\":false") && st[0].done[EX_PUSHUP]==0);
  assert(has(lastOf("set",1),"\"set_index\":1"));
  // gercek dinlenme: STOP -> 20 sn -> START
  run(20000); cmd("S1 START");
  std::string ev=Serial.out.substr(Serial.out.rfind("\"event\":\"start\""));
  assert(has(ev,"\"rest_measured\":true")); float r=num(ev,"rest_before_s"); assert(r>20&&r<23);
  cmd("S1 CANCEL");
  // ---- 7) Sirali tetikleme: iki sensor hic ayni yuvada tetiklenmedi ----
  assert(overlap==0);
  std::cout<<"OLED: "<<ui.screen<<"\n";
  std::cout<<"\nDuo firmware simulation passed (2 istasyon, kart atama/cikis, PROG, sade OLED akisi, kullanici degistirme, fazladan tekrar, buzzer, set JSON, dinlenme, sensor kopmasi, sirali tetikleme)\n";
}
