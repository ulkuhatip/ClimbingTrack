#pragma once
#include <stdint.h>
// Analog joystick (X/Y potansiyometre + SW buton) -> menu olaylari. Saf mantik: Arduino'ya bagli degil,
// bilgisayarda test edilir (tests/joystick_test.cpp). Okuma climbtrack_duo.ino da: analogRead(X/Y), digitalRead(SW).
// ESP32 ADC 12 bit: 0..4095, orta nokta modulden module ~1700..2100 arasi degisir.
// Modul 3V3 ile beslenmeli (5V verirseniz X/Y cikisi 3.3V'u asar).
enum JoyEv { JOY_NONE, JOY_UP, JOY_DOWN, JOY_LEFT, JOY_RIGHT, JOY_PRESS };

#ifndef JOY_LOW
#define JOY_LOW   1000   // bu degerin alti = bir yone itildi
#endif
#ifndef JOY_HIGH
#define JOY_HIGH  3000   // bu degerin ustu = ters yone itildi
#endif
#ifndef JOY_SWAP_XY
#define JOY_SWAP_XY 0    // modul 90 derece donukse 1
#endif
#ifndef JOY_INVERT_X
#define JOY_INVERT_X 0   // sag/sol ters calisiyorsa 1
#endif
#ifndef JOY_INVERT_Y
#define JOY_INVERT_Y 0   // yukari/asagi ters calisiyorsa 1
#endif

inline const char* joyName(JoyEv e){
  switch(e){case JOY_UP:return "UP";case JOY_DOWN:return "DOWN";case JOY_LEFT:return "LEFT";
            case JOY_RIGHT:return "RIGHT";case JOY_PRESS:return "PRESS";default:return "NONE";}
}

struct JoyDecoder {
  JoyEv held=JOY_NONE;              // su an tutulan yon
  uint32_t heldSince=0, lastRepeat=0;
  bool btn=false, btnRaw=false;     // debounce edilmis / ham buton durumu
  uint32_t btnChange=0;
  static const uint32_t REPEAT_DELAY=450, REPEAT_EVERY=180, DEBOUNCE=30;

  static JoyEv direction(int x,int y){
#if JOY_SWAP_XY
    int t=x;x=y;y=t;
#endif
#if JOY_INVERT_X
    x=4095-x;
#endif
#if JOY_INVERT_Y
    y=4095-y;
#endif
    int dx=x<JOY_LOW?-1:x>JOY_HIGH?1:0, dy=y<JOY_LOW?-1:y>JOY_HIGH?1:0;
    if(!dx&&!dy)return JOY_NONE;
    // Capraz itiste daha cok sapan eksen kazanir.
    if(dy&&(!dx||(y<2048?2048-y:y-2048)>=(x<2048?2048-x:x-2048)))return dy<0?JOY_UP:JOY_DOWN;
    return dx<0?JOY_LEFT:JOY_RIGHT;
  }
  // pressed: buton basili mi (INPUT_PULLUP ile digitalRead==LOW). Her loop turunda cagirin.
  JoyEv update(int x,int y,bool pressed,uint32_t now){
    if(pressed!=btnRaw){btnRaw=pressed;btnChange=now;}
    if(btnRaw!=btn && now-btnChange>=DEBOUNCE){btn=btnRaw;if(btn)return JOY_PRESS;}
    JoyEv d=direction(x,y);
    if(d!=held){held=d;heldSince=lastRepeat=now;return d;}       // yeni yon: hemen bir olay
    // Sag/sol basili tutulursa deger hizli degisir (hedef/dinlenme ayari). Yukari/asagi tekrarlamaz.
    if((d==JOY_LEFT||d==JOY_RIGHT) && now-heldSince>=REPEAT_DELAY && now-lastRepeat>=REPEAT_EVERY){
      lastRepeat=now;return d;
    }
    return JOY_NONE;
  }
};

// Gercek dinlenme: onceki setin STOP ani ile bu setin START ani arasindaki sure.
// Seans veya kullanici degisince sifirlanir (o zaman ilk setin dinlenmesi bilinmez).
struct RestClock {
  bool has=false; uint32_t stopAt=0;
  void reset(){has=false;}
  void onStop(uint32_t now){has=true;stopAt=now;}
  float seconds(uint32_t now)const{return has?(now-stopAt)/1000.0f:-1;}
};
