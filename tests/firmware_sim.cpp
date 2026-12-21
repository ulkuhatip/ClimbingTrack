// Gercek climbtrack.ino'yu bilgisayarda (taklit Arduino dosyalariyla) derler ve calistirir.
// Taklit joystick + taklit mesafe ile: menu, set baslat/durdur, tekrar sayimi, GERCEK dinlenme olcumu,
// seri JSON ciktisi ve OLED metni kontrol edilir. ESP32 derleyicisinin ve gercek donanimin yerini TUTMAZ.
// g++ -std=c++17 -Itests/stub -Ifirmware/climbtrack tests/firmware_sim.cpp -o sim && ./sim
#include <cassert>
#include <iostream>
#include "Arduino.h"
#include "Wire.h"
uint32_t g_ms=0; std::vector<ToneEv> g_tones; SerialT Serial; WireT Wire;
static int joyX=2048, joyY=2048, joySw=HIGH; static float distCm=50;
int (*g_analogRead)(int)=[](int p)->int{return p==32?joyX:p==33?joyY:2048;};
int (*g_digitalRead)(int)=[](int p)->int{return p==26?joySw:HIGH;};
unsigned long (*g_pulseIn)(int)=[](int)->unsigned long{return distCm<0?0:(unsigned long)(distCm*2/0.0343f);};
#include "../firmware/climbtrack/climbtrack.ino"

static void run(uint32_t ms){uint32_t end=g_ms+ms;while(g_ms<end){g_ms+=5;loop();}}
static void tap(int&axis,int v){axis=v;run(60);axis=2048;run(60);}   // joystick'i it-birak
static void press(){joySw=LOW;run(80);joySw=HIGH;run(80);}
static void cmd(const char*s){Serial.in.push_back(s);run(20);}
static bool saw(const std::string&s,size_t from){return Serial.out.find(s,from)!=std::string::npos;}
static std::string lastSet(){size_t p=Serial.out.rfind("{\"type\":\"set\"");assert(p!=std::string::npos);return Serial.out.substr(p,Serial.out.find('\n',p)-p);}
static void rep(){distCm=20;run(400);distCm=50;run(400);}            // uzak-yakin-uzak = 1 tekrar

int main(){
  setvbuf(stdout,nullptr,_IONBF,0);
  setup(); run(200);
  assert(saw("OLED OK",0) && saw("Joystick:",0));
  // ---- Menu: baslangic ekrani 5 satir, secili satir '>' ----
  assert(oled.screen.find(">Kullanici U01")!=std::string::npos);
  assert(oled.screen.find("[ SET BASLAT ]")!=std::string::npos);
  size_t m=Serial.out.size();
  tap(joyX,4095);                                      // sag: U01 -> U02
  assert(user=="U02" && saw("JOY RIGHT -> user=U02",m));
  tap(joyY,4095);                                      // asagi: Egzersiz satiri
  tap(joyX,4095);                                      // HANG
  assert(mode=="hang" && target==10);
  tap(joyX,0);                                         // geri BARFIKS (hedef 5)
  assert(mode=="pullup" && target==5);
  tap(joyY,4095);                                      // Hedef satiri
  joyX=0; run(1200); joyX=2048; run(60);               // sola basili tut: otomatik tekrar
  assert(target==1);
  tap(joyX,4095);tap(joyX,4095);                       // 3 tekrar
  assert(target==3);
  tap(joyY,4095); tap(joyX,0); tap(joyX,0);            // Dinlenme plani 90 -> 60
  assert(rest==60);
  tap(joyY,4095);                                      // SET BASLAT satiri
  assert(oled.screen.find(">[ SET BASLAT ]")!=std::string::npos);
  std::cout<<"\nMENU EKRANI: "<<oled.screen<<"\n";

  // ---- Set 1: joystick ile baslat, 3 tekrar, buton = STOP ----
  m=Serial.out.size(); press();
  assert(running && saw("JOY PRESS -> START",m) && saw("rest_before=60.0 s (planned, first set)",m));
  run(400);                                            // uzak konumda kalibrasyon (armed)
  rep();rep();rep();
  assert(tracker.reps==3);
  m=Serial.out.size(); press();
  assert(!running && saw("JOY PRESS -> STOP",m));
  std::string s1=lastSet(); std::cout<<"SET1: "<<s1<<"\n";
  assert(s1.find("\"user_id\":\"U02\"")!=std::string::npos && s1.find("\"actual\":3.00")!=std::string::npos);
  assert(s1.find("\"rest_before_s\":60.00,\"rest_measured\":false")!=std::string::npos);
  assert(s1.find("\"valid\":true")!=std::string::npos);

  // ---- Dinlenme: OLED ve seri durum satiri gecen sureyi gosterir ----
  run(4200);
  std::cout<<"DINLENME EKRANI: "<<oled.screen<<"\n";
  assert(oled.screen.find("DINLENME")!=std::string::npos && oled.screen.find("gecen 4s")!=std::string::npos);
  assert(saw(" rest=4.",Serial.out.size()-400));
  run(43000);                                          // toplam ~47 sn dinlen

  // ---- Set 2: dinlenme ekraninda butona bas = START; olculen dinlenme JSON'a yazilir ----
  m=Serial.out.size(); press();
  assert(running && saw("(measured)",m));
  run(400); rep(); rep();
  cmd("STOP");                                         // seri komut da calismaya devam ediyor
  std::string s2=lastSet(); std::cout<<"SET2: "<<s2<<"\n";
  assert(s2.find("\"set_index\":2")!=std::string::npos && s2.find("\"rest_measured\":true")!=std::string::npos);
  float r2=atof(s2.substr(s2.find("rest_before_s\":")+15).c_str());
  assert(r2>46.5 && r2<48.0);                          // ~47 sn (4 + 43 + buton gecikmesi)
  run(3100);                                           // set sonu ozeti -> dinlenme ekrani
  std::cout<<"OZET SONRASI: "<<oled.screen<<"\n";

  // ---- Dinlenmede joystick: menu acilir, START satirinda; kullanici degisirse sayac sifirlanir ----
  tap(joyY,0);
  assert(menuOpen && oled.screen.find("[ SET BASLAT ]")!=std::string::npos);
  tap(joyY,4095);                                      // asagi: START satirindan basa (Kullanici) doner
  for(int i=0;i<MI_COUNT;i++)if(menuSel!=MI_USER)tap(joyY,4095);
  assert(menuSel==MI_USER);
  tap(joyX,4095);                                      // U03: baska kullanici
  assert(user=="U03" && !restClock.has);
  m=Serial.out.size(); tap(joyY,0); press();          // UP -> SET BASLAT, bas
  assert(running && saw("(planned, first set)",m));    // yeni kullanicinin ilk seti: plan degeri
  run(400); rep(); press();

  // ---- SESSION komutu da dinlenme saatini sifirlar ----
  run(5000); cmd("SESSION s2"); assert(!restClock.has && setIndex==1);

  // ---- Set sirasinda joystick yonleri degeri degistirmez ----
  cmd("START"); float t=target; tap(joyX,4095); assert(target==t && user=="U03"); cmd("STOP");
  std::cout<<"\nFirmware simulation passed (menu, joystick START/STOP, measured rest, serial JSON, OLED)\n";
}
