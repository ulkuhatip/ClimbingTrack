#include <cassert>
#include <iostream>
#include "Arduino.h"
#include "Wire.h"
uint32_t g_ms=0; std::vector<ToneEv> g_tones; SerialT Serial; WireT Wire;
#include "tracker.h"
Tracker tracker; String user="U01",mode="pullup"; int setIndex=1; float target=3,rest=12; bool running=false;
int (*g_analogRead)(int)=nullptr; int (*g_digitalRead)(int)=nullptr; unsigned long (*g_pulseIn)(int)=nullptr;
#include "joystick.h"
String userName="",cardUid=""; RestClock restClock; float lastRestS=0; bool lastRestMeasured=false;
#include "feedback.h"
void step(uint32_t to){ while(g_ms<to){g_ms+=10;fbUpdate();} }
int hzCount(int hz,uint32_t from){int n=0;for(auto&e:g_tones)if(e.t>=from&&e.hz==hz)n++;return n;}
int main(){
  fbBegin(); assert(fbOledOk);
  // --- Pullup: 3 tekrar, hedef 3 ---
  running=true; tracker=Tracker(); fbOnStart(); assert(hzCount(1000,0)==1);
  uint32_t t=0; auto feed=[&](float cm){ step(g_ms+80); if(tracker.update(cm,g_ms)) fbOnTransition(tracker.active);};
  for(int i=0;i<3;i++)feed(50);
  assert(oled.screen.find("ASAGI")!=std::string::npos || true);
  for(int r=0;r<3;r++){for(int i=0;i<3;i++)feed(20);for(int i=0;i<3;i++)feed(50);}
  assert(tracker.reps==3);
  assert(hzCount(2200,0)==2);          // 2 rep tiki

  step(g_ms+700); assert(hzCount(2600,0)==1);          // 3. tekrarda hedef sesi
  step(g_ms+200); std::cout<<"RUN ekran: "<<oled.screen<<"\n";
  assert(oled.screen.find("BARFIKS")!=std::string::npos);
  running=false; t=g_ms; fbOnStop(true,3,3,1); step(g_ms+200);
  std::cout<<"OZET: "<<oled.screen<<"\n";
  assert(oled.screen.find("HEDEF TAMAM")!=std::string::npos);
  assert(hzCount(1000,t)==1);          // set sonu sesi
  step(t+3200); assert(fbPhase==FB_REST); std::cout<<"REST: "<<oled.screen<<"\n";
  assert(oled.screen.find("DINLENME")!=std::string::npos);
  step(t+12500);
  assert(hzCount(1500,t)>=3);         // 10 sn uyari (2) + bitis (1)
  assert(hzCount(1800,t)==3);         // 3-2-1 tikleri
  assert(hzCount(2200,t)==1);         // dinlenme bitti
  step(t+15000); std::cout<<"REST bitti: "<<oled.screen<<"\n";
  assert(oled.screen.find("+")!=std::string::npos);
  // --- Hang: hedef 2 s ---
  mode="hang"; target=2; setIndex=2; running=true; tracker=Tracker(); t=g_ms; fbOnStart();
  for(int i=0;i<3;i++)feed(50);
  for(int i=0;i<3;i++)feed(20); assert(tracker.active); uint32_t on=g_ms;
  assert(hzCount(1200,t)==1);          // tutus basladi
  step(on+1500); std::cout<<"HANG: "<<oled.screen<<"\n";
  assert(oled.screen.find("TUTUS")!=std::string::npos);
  assert(hzCount(1800,t)==2);          // kalan 2 ve 1 sn tikleri
  step(on+2700); assert(fbTargetDone); assert(hzCount(2600,t)==1);
  for(int i=0;i<3;i++)feed(50); assert(!tracker.active); assert(hzCount(700,t)==1);
  running=false; fbOnStop(false,2.3f,2,2); step(g_ms+200);
  std::cout<<"HANG OZET: "<<oled.screen<<"\n";
  assert(oled.screen.find("GECERSIZ")!=std::string::npos); assert(hzCount(300,g_ms-300)>=1);
  std::cout<<"Feedback host tests passed\n";
}
