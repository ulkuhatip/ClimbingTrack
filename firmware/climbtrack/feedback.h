#pragma once
// OLED ekran + buzzer geri bildirimi. Bloklamayan (delay yok) tasarim.
// climbtrack.ino'daki global degiskenleri okur, olcum mantigini DEGISTIRMEZ.
// Kutuphane: U8g2 (Arduino Library Manager -> "U8g2", olikraus).
// Fiziksel olarak HENUZ test edilmedi; bilgisayarda taklit (stub) dosyalariyla test edildi.
#include <Arduino.h>
#include <Wire.h>
#include "pins.h"
#include "tracker.h"

// ---- Ayarlar ----
#ifndef ENABLE_OLED
#define ENABLE_OLED 1       // OLED yoksa 0 yapin
#endif
#ifndef ENABLE_BUZZER
#define ENABLE_BUZZER 1     // Buzzer yoksa 0 yapin
#endif
#define OLED_SH1106 0       // Ekran SH1106 ise (1.3" modullerin cogu) 1 yapin
#define OLED_ADDR 0x3C      // Bazi moduller 0x3D
#define BUZZER_PASSIVE 1    // 1: pasif buzzer (tone ile), 0: aktif buzzer (HIGH = ses)
#define SUMMARY_MS 3000     // Set sonu ozet ekrani suresi

// climbtrack.ino'da tanimli
extern Tracker tracker;
extern String user, mode;
extern int setIndex;
extern float target, rest;
extern bool running;
#include "menu.h"             // joystick menusu (user/mode/target/rest globallerini kullanir)
extern RestClock restClock;   // gercek dinlenme saati (climbtrack.ino)
extern float lastRestS;       // son baslatilan setin dinlenmesi (sn)
extern bool lastRestMeasured; // true: olculdu, false: seansin ilk seti, plan degeri yazildi

#if ENABLE_OLED
#include <U8g2lib.h>
#if OLED_SH1106
U8G2_SH1106_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, PIN_I2C_SCL, PIN_I2C_SDA);
#else
U8G2_SSD1306_128X64_NONAME_F_HW_I2C oled(U8G2_R0, U8X8_PIN_NONE, PIN_I2C_SCL, PIN_I2C_SDA);
#endif
#endif

// ---------------- Buzzer: kucuk desen calici ----------------
struct Tone { uint16_t hz, ms; };   // hz=0 -> sessiz
static const Tone SND_START[]  = {{1000,80},{0,60},{1500,120}};
static const Tone SND_REP[]    = {{2200,40}};
static const Tone SND_HOLD_ON[]= {{1200,60}};
static const Tone SND_HOLD_OFF[]={{700,120}};
static const Tone SND_TICK[]   = {{1800,50}};
static const Tone SND_TARGET[] = {{2000,100},{0,70},{2000,100},{0,70},{2600,250}};
static const Tone SND_SET_END[]= {{1000,450}};
static const Tone SND_INVALID[]= {{300,150},{0,100},{300,400}};
static const Tone SND_REST_10[]= {{1500,80},{0,80},{1500,80}};
static const Tone SND_REST_END[]={{1500,200},{0,100},{2200,400}};
#define PLAY(p,prio) fbPlay(p, sizeof(p)/sizeof(p[0]), prio)

static const Tone* fbPat=nullptr; static uint8_t fbPatLen=0, fbPatIdx=0, fbPatPrio=0;
static uint32_t fbStepAt=0;

static void fbOut(uint16_t hz){
#if ENABLE_BUZZER
#if BUZZER_PASSIVE
  if(hz) tone(PIN_BUZZER,hz); else noTone(PIN_BUZZER);
#else
  digitalWrite(PIN_BUZZER, hz?HIGH:LOW);
#endif
#endif
}
// Yuksek oncelikli ses (set sonu, hedef) dusuk oncelikli bir tik ile kesilmez.
static void fbPlay(const Tone* p,uint8_t n,uint8_t prio){
  if(fbPat && prio<fbPatPrio) return;
  fbPat=p;fbPatLen=n;fbPatIdx=0;fbPatPrio=prio;fbStepAt=millis();fbOut(p[0].hz);
}
static void fbSoundUpdate(uint32_t now){
  if(!fbPat || now-fbStepAt<fbPat[fbPatIdx].ms) return;
  fbStepAt=now;
  if(++fbPatIdx>=fbPatLen){fbPat=nullptr;fbOut(0);return;}
  fbOut(fbPat[fbPatIdx].hz);
}

// ---------------- Durum ----------------
enum FbPhase { FB_IDLE, FB_RUN, FB_SUMMARY, FB_REST };
static FbPhase fbPhase=FB_IDLE;
static bool fbOledOk=false, fbTargetDone=false, fbLastValid=true;
static float fbLastCm=-1, fbLastActual=0, fbLastTarget=0;
static int fbLastSet=0, fbLastTick=-1;
static uint32_t fbStopAt=0, fbLastDraw=0;

void fbSetDistance(float cm){ fbLastCm=cm; }

void fbBegin(){
#if ENABLE_BUZZER
  pinMode(PIN_BUZZER,OUTPUT); digitalWrite(PIN_BUZZER,LOW);
#endif
#if ENABLE_OLED
  Wire.begin(PIN_I2C_SDA,PIN_I2C_SCL);
  Wire.beginTransmission(OLED_ADDR);
  fbOledOk = Wire.endTransmission()==0;   // ekran yoksa I2C ile zaman kaybetme
  if(fbOledOk){
    oled.setI2CAddress(OLED_ADDR*2);
    oled.begin();
    oled.setBusClock(400000);
    Serial.println("OLED OK");
  } else Serial.println("OLED bulunamadi (0x3C) - ekransiz devam");
#endif
}

void fbOnStart(){
  fbPhase=FB_RUN; fbTargetDone=false; fbLastTick=-1;
  PLAY(SND_START,2);
}

// Tracker NEAR/FAR gecisinde cagrilir (active = yeni durum).
void fbOnTransition(bool active){
  if(mode=="pullup"){
    if(!active){                                 // yukaridan inis = 1 tekrar
      if(!fbTargetDone && tracker.reps>=(unsigned)target){fbTargetDone=true;PLAY(SND_TARGET,2);}
      else PLAY(SND_REP,1);
    }
  } else {
    if(active){fbLastTick=-1;PLAY(SND_HOLD_ON,1);} else PLAY(SND_HOLD_OFF,1);
  }
}

void fbOnStop(bool valid,float actual,float tgt,int setIdx){
  fbPhase=FB_SUMMARY; fbStopAt=millis(); fbLastTick=-1;
  menuOnStop();
  fbLastValid=valid; fbLastActual=actual; fbLastTarget=tgt; fbLastSet=setIdx;
  fbPat=nullptr;                                 // set sonu sesi her seyi keser
  if(valid) PLAY(SND_SET_END,3); else PLAY(SND_INVALID,3);
}

// Hang hedefi icin geri sayim tikleri ve hedef sesi; dinlenme uyarilari.
static void fbTimers(uint32_t now){
  if(fbPhase==FB_RUN && running && mode=="hang" && tracker.active){
    uint32_t hold=now-tracker.activeStart, tgtMs=(uint32_t)(target*1000);
    if(!fbTargetDone && hold>=tgtMs){fbTargetDone=true;PLAY(SND_TARGET,2);}
    else if(!fbTargetDone && tgtMs>hold){
      int left=(tgtMs-hold+999)/1000;            // kalan saniye (yukari yuvarla)
      if(left<=3 && left!=fbLastTick){fbLastTick=left;PLAY(SND_TICK,1);}
    }
  }
  if(fbPhase==FB_SUMMARY && now-fbStopAt>=SUMMARY_MS) fbPhase=FB_REST;
  if(fbPhase==FB_SUMMARY || fbPhase==FB_REST){   // dinlenme set bitince baslar
    int left=(int)rest-(int)((now-fbStopAt)/1000);
    if(left!=fbLastTick){
      if(left==10) PLAY(SND_REST_10,1);
      else if(left>=1 && left<=3) PLAY(SND_TICK,1);
      else if(left==0) PLAY(SND_REST_END,2);
      fbLastTick=left;
    }
  }
}

#if ENABLE_OLED
static void fbBar(int y,float ratio){
  if(ratio<0)ratio=0;
  if(ratio>1)ratio=1;
  oled.drawFrame(0,y,128,6); oled.drawBox(1,y+1,(int)(126*ratio),4);
}
static void fbDraw(uint32_t now){
  char b[32];
  bool hang = mode=="hang";
  oled.clearBuffer();
  oled.setFont(u8g2_font_6x10_tf);
  snprintf(b,sizeof b,"%s %s SET%d",user.c_str(),hang?"HANG":"BARFIKS",fbPhase==FB_SUMMARY?fbLastSet:setIndex);
  oled.drawStr(0,9,b);
  oled.drawHLine(0,11,128);

  if(fbPhase==FB_RUN){
    if(!tracker.armed){
      oled.drawStr(0,28,"Uzak konuma gec");
      oled.drawStr(0,40,"(kalibrasyon: FAR)");
    } else if(!hang){
      oled.setFont(u8g2_font_logisoso24_tn);
      snprintf(b,sizeof b,"%u",tracker.reps); oled.drawStr(0,40,b);
      oled.setFont(u8g2_font_6x10_tf);
      snprintf(b,sizeof b,"/ %.0f tekrar",target); oled.drawStr(48,28,b);
      oled.drawStr(48,40,tracker.active?"YUKARI":"ASAGI");
      fbBar(44,tracker.reps/(target>0?target:1));
    } else {
      uint32_t hold=tracker.active?now-tracker.activeStart:0;
      oled.setFont(u8g2_font_logisoso24_tn);
      snprintf(b,sizeof b,"%.1f",hold/1000.0f); oled.drawStr(0,40,b);
      oled.setFont(u8g2_font_6x10_tf);
      snprintf(b,sizeof b,"/ %.1f s",target); oled.drawStr(70,28,b);
      oled.drawStr(70,40,tracker.active?"TUTUS":"BEKLE");
      fbBar(44,hold/(target*1000.0f));
    }
  } else if(fbPhase==FB_SUMMARY){
    snprintf(b,sizeof b,"SET %d BITTI  dinl %.0fs%s",fbLastSet,lastRestS,lastRestMeasured?"":"*"); oled.drawStr(0,26,b);
    if(hang) snprintf(b,sizeof b,"%.1f / %.1f s",fbLastActual,fbLastTarget);
    else     snprintf(b,sizeof b,"%.0f / %.0f tekrar",fbLastActual,fbLastTarget);
    oled.drawStr(0,39,b);
    oled.drawStr(0,52,!fbLastValid?"GECERSIZ - kaydedilmez":fbLastActual>=fbLastTarget?"HEDEF TAMAM":"Hedef altinda");
  } else if(fbPhase==FB_REST && !menuOpen){
    int left=(int)rest-(int)((now-fbStopAt)/1000);
    oled.drawStr(0,24,left>0?"DINLENME":"DINLENME BITTI");
    oled.setFont(u8g2_font_logisoso24_tn);
    if(left>0) snprintf(b,sizeof b,"%d",left); else snprintf(b,sizeof b,"+%d",-left);
    oled.drawStr(0,52,b);
    oled.setFont(u8g2_font_6x10_tf);
    snprintf(b,sizeof b,"gecen %.0fs",restClock.seconds(now)); oled.drawStr(64,34,b);  // olculen dinlenme
    oled.drawStr(64,46,left>0?"sn kaldi":"");
    oled.drawStr(64,56,"bas=START");
  } else {                                       // FB_IDLE veya dinlenmede acilan menu
    oled.setFont(u8g2_font_5x7_tf);
    for(int i=0;i<MI_COUNT;i++){menuLine(i,b,sizeof b);oled.drawStr(0,20+i*8,b);}
  }
  // Alt satir: canli mesafe (sensorun gercekten olctugunu gostermek icin)
  oled.setFont(u8g2_font_5x7_tf);
  char r[16]="";
  if(!running && restClock.has) snprintf(r,sizeof r,"  dinl %.0fs",restClock.seconds(now));
  if(fbLastCm>=0) snprintf(b,sizeof b,"%.1f cm  %s%s",fbLastCm,running?"RUN":"IDLE",r);
  else snprintf(b,sizeof b,"NO ECHO  %s%s",running?"RUN":"IDLE",r);
  oled.drawStr(0,63,b);
  oled.sendBuffer();
}
#endif

// loop() icinde HER turda cagirin (80 ms ornekleme beklemesinden once).
void fbUpdate(){
  uint32_t now=millis();
  fbSoundUpdate(now);
  fbTimers(now);
#if ENABLE_OLED
  if(fbOledOk && now-fbLastDraw>=150){fbLastDraw=now;fbDraw(now);}
#endif
}
