#pragma once
// Ortak buzzer, bloklamayan desen calici (delay yok).
// Iki istasyon ayni buzzer'i kullanir: Istasyon 1 = tek bip, Istasyon 2 = cift kisa bip (kulakla ayirt edilir).
// Sesler: gecerli tam tekrar = kisa bip, set kaydedildi = orta bip, egzersiz tamam = uc bip + uzun,
// oturum kapandi (cikis) = inen iki ton. Hicbiri olcumu veya diger istasyonu bekletmez.
#include <Arduino.h>
#include "config.h"

struct Beep { uint16_t ms; bool on; uint16_t hz; };
enum Snd : uint8_t { SND_REP, SND_HALF, SND_TARGET, SND_START, SND_STOP, SND_INVALID, SND_HOLD_ON, SND_HOLD_OFF,
                     SND_REST_10, SND_REST_END, SND_CARD, SND_ERROR, SND_TICK, SND_EX_DONE, SND_LOGOUT, SND_COUNT };

struct Buzzer {
  Beep q[16]; uint8_t n=0, i=0, prio=0; uint32_t stepAt=0; bool active=false;
  void begin(){
#if ENABLE_BUZZER
    pinMode(PIN_BUZZER,OUTPUT); digitalWrite(PIN_BUZZER,LOW);
#endif
  }
  void out(bool on,uint16_t hz){
#if ENABLE_BUZZER
#if BUZZER_PASSIVE
    if(on) tone(PIN_BUZZER,hz); else noTone(PIN_BUZZER);
#else
    (void)hz; digitalWrite(PIN_BUZZER,on?HIGH:LOW);
#endif
#endif
  }
  void add(uint16_t ms,bool on,uint16_t hz=2000){if(n<16)q[n++]={ms,on,hz};}
  // station: 1 veya 2 (0 = ortak ses). prio: dusuk oncelikli ses yuksek oncelikliyi kesmez.
  void play(Snd s,uint8_t station,uint8_t p,uint32_t now){
    if(active && p<prio) return;
    n=0;i=0;prio=p;
    uint16_t hz=station==2?2600:1900;
    uint8_t reps=station==2?2:1;      // istasyon imzasi
    switch(s){
      case SND_REP:      for(uint8_t k=0;k<reps;k++){add(station==2?35:70,true,hz);add(50,false);} break;
      case SND_HALF:     add(30,true,hz/2);add(40,false); break;
      case SND_TICK:     add(25,true,hz);add(20,false); break;
      case SND_HOLD_ON:  for(uint8_t k=0;k<reps;k++){add(60,true,hz);add(60,false);} break;
      case SND_HOLD_OFF: add(150,true,hz/2);add(50,false); break;
      case SND_TARGET:   for(uint8_t k=0;k<3;k++){add(90,true,hz);add(70,false);} add(260,true,hz+400); break;
      case SND_START:    for(uint8_t k=0;k<reps;k++){add(80,true,hz);add(70,false);} add(160,true,hz+300); break;
      case SND_STOP:     for(uint8_t k=0;k<reps;k++){add(200,true,hz);add(90,false);} break;   // set kaydedildi
      case SND_EX_DONE:  for(uint8_t k=0;k<3;k++){add(70,true,hz);add(60,false);} add(300,true,hz+300); break;
      case SND_LOGOUT:   add(160,true,hz+300);add(60,false);add(260,true,hz-500); break;
      case SND_INVALID:  add(150,true,400);add(100,false);add(400,true,400); break;
      case SND_REST_10:  for(uint8_t k=0;k<reps;k++){add(80,true,hz);add(80,false);} break;
      case SND_REST_END: for(uint8_t k=0;k<reps;k++){add(200,true,hz);add(100,false);} add(400,true,hz+400); break;
      case SND_CARD:     add(150,true,2200); break;            // arkadasin kodundaki beep(150)
      case SND_ERROR:    add(300,true,500); break;             // arkadasin kodundaki bilinmeyen kart beep(300)
      default: return;
    }
    add(1,false);
    active=true; stepAt=now; out(q[0].on,q[0].hz);
  }
  void update(uint32_t now){
    if(!active || now-stepAt<q[i].ms) return;
    stepAt=now;
    if(++i>=n){active=false;out(false,0);return;}
    out(q[i].on,q[i].hz);
  }
};
