#pragma once
// Sade OLED (SSD1306 128x64, Adafruit) + joystick arayuzu.
// Her istasyonun KENDI ekran durumu vardir. SAG/SOL ile kullanici degistirmek diger istasyonun olcumunu,
// setini veya dinlenme saatini durdurmaz. Ekran 200 ms'de bir cizilir; hicbir sey bloklamaz.
//
// AKIS (secili kullanici icin):
//   KART OKUTUN --RFID--> ANA MENU:  HEDEF / CIKIS
//   HEDEF -> egzersiz listesi (antrenorun programi):  SINAV / SQUAT / PLANK / HANGBOARD / GERI
//   egzersiz -> "SW: SET 1 BASLAT" -> sayim -> "SW: SETI BITIR" (sonuc kaydedilir) -> dinlenme -> "SW: SET 2 BASLAT" ...
//   tum setler bitince "TAMAMLANDI" -> SW: listeye don, baska egzersiz secilir
//   Ayni kart tekrar okutulursa cikis; set suruyorsa once onay sorulur (KAYDET VE CIK / KAYDETMEDEN CIK / VAZGEC).
// Hedefe ulasmak seti BITIRMEZ: sporcu fazladan tekrar yapabilir, seti SW ile kendisi bitirir.
#include <Arduino.h>
#include <ctype.h>
#include "config.h"
#include "station.h"
#include "joystick.h"
#include "buzzer.h"
#if ENABLE_OLED
#include <Wire.h>
#include <Adafruit_GFX.h>
#include <Adafruit_SSD1306.h>
static Adafruit_SSD1306 display(128, 64, &Wire, -1);
#endif

extern Station st[2];
extern Buzzer bz;
extern const uint8_t NST;
void startStation(uint8_t idx,uint32_t now);
void stopStation(uint8_t idx,uint32_t now);
void cancelStation(uint8_t idx,uint32_t now);
void logoutStation(uint8_t idx,uint32_t now);

enum Scr : uint8_t { V_MAIN, V_LIST, V_EX, V_CONFIRM };
enum ConfirmRow : uint8_t { CF_SAVE, CF_DISCARD, CF_BACK, CF_COUNT };
struct StView { Scr scr=V_MAIN; uint8_t row=0; uint8_t crow=CF_SAVE; Scr back=V_MAIN; };

// OLED yazi tipi ASCII: Turkce harfsiz basliklar
inline const char* exTitle(uint8_t e){static const char* k[]={"SINAV","SQUAT","PLANK","HANGBOARD"};return e<EX_COUNT?k[e]:"?";}
inline const char* dispName(const Station& s){ return s.name[0]?s.name:(s.user[0]?s.user:"-"); }

struct Ui {
  bool oledOk=false;
  uint8_t sel=0;                 // secili istasyon (joystick komutlari yalnizca buna uygulanir)
  StView v[2];
  uint32_t lastDraw=0, lastInput=0, toastUntil=0;
  char toast[24]="";
  char screen[480]="";           // son cizilen metin (testler ve seri hata ayiklama icin)

  void begin(){
#if ENABLE_OLED
    Wire.begin();                           // kart tanimindaki SDA/SCL (arkadasin kodu gibi)
    Wire.setClock(400000);                  // 1 KB tampon ~25 ms'de gonderilir
    oledOk=display.begin(SSD1306_SWITCHCAPVCC,OLED_ADDR);
    Serial.printf("{\"type\":\"info\",\"msg\":\"OLED %s\"}\n",oledOk?"OK":"NOT FOUND (0x3C) - continuing without display");
    if(oledOk){ display.setTextWrap(false); display.clearDisplay(); display.setTextColor(SSD1306_WHITE); drawWelcome(); display.display(); }
#endif
  }
  void say(const char* m,uint32_t now,uint32_t ms=1800){strncpy(toast,m,23);toast[23]=0;toastUntil=now+ms;}

  uint8_t userCount()const{ uint8_t u=0; for(uint8_t i=0;i<NST;i++) if(st[i].hasUser())++u; return u; }
  // Kullanicisi olmayan istasyonun ekrani sifirlanir; secili istasyon bos kaldiysa dolu olana gecilir.
  void syncMode(uint32_t now){
    (void)now;
    for(uint8_t i=0;i<2;i++) if(i>=NST||!st[i].hasUser()) v[i]=StView();
    if(sel>=NST||!st[sel].hasUser()){ for(uint8_t i=0;i<NST;i++) if(st[i].hasUser()){sel=i;return;} sel=0; }
  }
  void focus(uint8_t i){ if(i<NST) sel=i; }
  void loggedIn(uint8_t i){ if(i<2){ v[i]=StView(); focus(i); } }
  void askLogout(uint8_t i){
    if(i>=NST)return;
    StView& w=v[i]; if(w.scr!=V_CONFIRM) w.back=w.scr;
    w.scr=V_CONFIRM; w.crow=CF_SAVE; sel=i;
  }
  static uint8_t firstOpen(const Station& s){ for(uint8_t e=0;e<EX_COUNT;e++) if(!s.exDone(e)) return e; return EX_COUNT; }
  void openExercise(uint8_t i,uint8_t e){
    Station& s=st[i]; if(s.running()||e>=EX_COUNT) return;
    s.setExercise(e); v[i].scr=V_EX;
  }

  // ---- joystick ----
  void onJoy(JoyEv e,uint32_t now){
    if(e==JOY_NONE)return;
    lastInput=now;
    if(sel>=NST)sel=0;
    Station& s=st[sel]; StView& w=v[sel];
    if(!s.hasUser()){ if(e==JOY_PRESS) say("KART OKUTUN",now,1200); return; }
    // iki kullanici: SAG/SOL secili kullaniciyi degistirir (onay ekrani haric)
    if((e==JOY_LEFT||e==JOY_RIGHT)&&w.scr!=V_CONFIRM){
      if(userCount()==2){ sel=1-sel; char m[24]; snprintf(m,24,"SECILI: %.13s",dispName(st[sel])); say(m,now,900); }
      return;
    }
    switch(w.scr){
      case V_MAIN:
        if(e==JOY_UP||e==JOY_DOWN) w.row=w.row?0:1;
        else if(e==JOY_PRESS){
          if(w.row==0){ w.scr=V_LIST; w.row=firstOpen(s); }
          else if(s.running()) askLogout(sel);
          else logoutStation(sel,now);
        }
        break;
      case V_LIST:
        if(e==JOY_UP) w.row=(w.row+EX_COUNT)%(EX_COUNT+1);
        else if(e==JOY_DOWN) w.row=(w.row+1)%(EX_COUNT+1);
        else if(e==JOY_PRESS){ if(w.row>=EX_COUNT){ w.scr=V_MAIN; w.row=0; } else openExercise(sel,w.row); }
        break;
      case V_EX:
        if(e==JOY_PRESS){
          if(s.running()) stopStation(sel,now);                       // seti bitir: sonuc kaydedilir
          else if(s.exDone(s.ex)){ w.scr=V_LIST; w.row=firstOpen(s); }
          else startStation(sel,now);                                 // sonraki set
        } else if(!s.running()){ w.scr=V_LIST; w.row=s.ex; }          // YUKARI/ASAGI: listeye don (set yokken)
        break;
      case V_CONFIRM:
        if(e==JOY_UP) w.crow=(w.crow+CF_COUNT-1)%CF_COUNT;
        else if(e==JOY_DOWN) w.crow=(w.crow+1)%CF_COUNT;
        else if(e==JOY_PRESS){
          uint8_t i=sel;
          if(w.crow==CF_SAVE){ stopStation(i,now); logoutStation(i,now); }
          else if(w.crow==CF_DISCARD){ cancelStation(i,now); logoutStation(i,now); }
          else w.scr=s.running()?V_EX:w.back;
        }
        break;
    }
  }

  // ---- cizim yardimcilari ----
  void line(const char* t,int x,int y,int size=1,bool inv=false,int invW=128){
    size_t L=strlen(screen);
    if(L<sizeof(screen)-2) snprintf(screen+L,sizeof(screen)-L,"%s|",t);
#if ENABLE_OLED
    if(!oledOk)return;
    display.setTextSize(size);
    if(inv){display.fillRect(x,y,invW,size*8+2,SSD1306_WHITE);display.setTextColor(SSD1306_BLACK);}
    else display.setTextColor(SSD1306_WHITE);
    display.setCursor(x+(inv?2:0),y+(inv?1:0));
    display.print(t);
    display.setTextColor(SSD1306_WHITE);
#else
    (void)x;(void)y;(void)size;(void)inv;(void)invW;
#endif
  }
  // Ust bant: baslik + hangi kullanici secili ([1] 2 = Kullanici 1 secili, iki kullanici aktif)
  void header(const char* title){
    char b[32]; const char* tag=userCount()==2?(sel?"1 [2]":"[1] 2"):(sel?" IST2":" IST1");
    snprintf(b,sizeof b,"%-15.15s%s",title,tag); line(b,0,0,1,true,128);
  }
  void drawWelcome(){
    line("ClimbTrack",4,8,2);
#if ENABLE_OLED
    if(oledOk)display.drawLine(0,29,127,29,SSD1306_WHITE);
#endif
    line("KART OKUTUN",31,36);
#if ENABLE_WIFI
    line(netConnected()?"WiFi: BAGLI":"WiFi: baglaniyor...",16,52);
#else
    line("USB ile bagli",25,52);
#endif
  }
  void drawMain(){
    Station& s=st[sel]; StView& w=v[sel]; char b[32];
    snprintf(b,sizeof b,"%.14s",dispName(s)); header(b);
    line(w.row==0?"> HEDEF":"  HEDEF",4,16,2);
    line(w.row==1?"> CIKIS":"  CIKIS",4,34,2);
    if(userCount()==2) line("SAG/SOL: KULLANICI",0,56);
    else line(s.progId?"PROGRAM: ANTRENOR":"PROGRAM: VARSAYILAN",0,56);
  }
  void drawList(){
    Station& s=st[sel]; StView& w=v[sel]; char b[32];
    header("HEDEF");
    for(uint8_t r=0;r<=EX_COUNT;r++){
      const char* c=w.row==r?">":" ";
      if(r==EX_COUNT) snprintf(b,sizeof b,"%sGERI",c);
      else if(s.exDone(r)) snprintf(b,sizeof b,"%s%-10s TAMAM",c,exTitle(r));
      else snprintf(b,sizeof b,"%s%-10s %u/%u SET",c,exTitle(r),(unsigned)s.done[r],(unsigned)s.plan[r].sets);
      line(b,0,12+r*10);
    }
  }
  void drawEx(uint32_t now){
    Station& s=st[sel]; uint8_t e=s.ex; const ExPlan& P=s.plan[e]; bool rep=exIsReps(e); char b[32];
    header(exTitle(e));
    const char* unit=rep?"TEKRAR":"SN";
    if(s.running()){
      snprintf(b,sizeof b,"SET %u/%u",(unsigned)s.done[e]+1,(unsigned)P.sets); line(b,0,13);
      float cur=rep?(float)s.motion.full:s.motion.currentHoldMs(now)/1000.0f;
      snprintf(b,sizeof b,"%.0f/%.0f",cur,s.setTarget); line(b,0,24,2);
      line(unit,(int)strlen(b)*12+4,31);
      bool sens=s.sensorOk(now)&&s.dist>=2;
      if(!sens) snprintf(b,sizeof b,"SENSOR YOK");
      else if(rep&&!s.motion.armed) snprintf(b,sizeof b,"BASLANGIC KONUMU");
      else if(cur>=s.setTarget) snprintf(b,sizeof b,cur>s.setTarget&&rep?"HEDEF +%.0f  DEVAM!":"HEDEF TAMAM",cur-s.setTarget);
      else if(!rep) snprintf(b,sizeof b,"%s",s.motion.holding?"POZISYONDA":"POZISYON DISI");
      else if(s.motion.half) snprintf(b,sizeof b,"YARIM: %u",(unsigned)s.motion.half);
      else b[0]=0;
      if(b[0]) line(b,0,43);
      line("SW: SETI BITIR",0,55);
      return;
    }
    if(s.exDone(e)){
      snprintf(b,sizeof b,"TAMAMLANDI %u/%u SET",(unsigned)s.done[e],(unsigned)P.sets); line(b,0,16);
      if(s.lastRes.has&&s.lastRes.ex==e){ snprintf(b,sizeof b,"SON SET: %.0f/%.0f %s",s.lastRes.actual,s.lastRes.target,unit); line(b,0,28); }
      line("SW: LISTEYE DON",0,55);
      return;
    }
    uint8_t d=s.done[e];
    if(s.lastRes.has&&s.lastRes.ex==e&&!s.lastRes.valid){ line("GECERSIZ OLCUM",0,13); line("SETI TEKRARLAYIN",0,23); }
    else if(d&&s.lastRes.has&&s.lastRes.ex==e){
      snprintf(b,sizeof b,"SET %u/%u KAYDEDILDI",(unsigned)d,(unsigned)P.sets); line(b,0,13);
      snprintf(b,sizeof b,"%.0f/%.0f %s",s.lastRes.actual,s.lastRes.target,unit); line(b,0,23);
    } else {
      snprintf(b,sizeof b,"SET %u/%u",(unsigned)d+1,(unsigned)P.sets); line(b,0,13);
      snprintf(b,sizeof b,"HEDEF %.0f %s",P.target,unit); line(b,0,23);
    }
    float r=s.restSeconds(now);
    if(s.state==ST_REST&&r>=0) snprintf(b,sizeof b,"DINLENME %.0f/%.0f SN",r,s.restPlan);
    else snprintf(b,sizeof b,"DINLENME %.0f SN",P.rest);
    line(b,0,34);
    line("ASAGI: LISTE",0,45);
    snprintf(b,sizeof b,"SW: SET %u BASLAT",(unsigned)d+1); line(b,0,55);
  }
  void drawConfirm(){
    StView& w=v[sel];
    header("SET DEVAM EDIYOR");
    const char* items[CF_COUNT]={"KAYDET VE CIK","KAYDETMEDEN CIK","VAZGEC"};
    for(uint8_t i=0;i<CF_COUNT;i++){ char b[24]; snprintf(b,sizeof b,"%s%s",w.crow==i?"> ":"  ",items[i]); line(b,0,16+i*12); }
  }

  void update(uint32_t now){
    if(sel>=NST)sel=0;
    for(uint8_t i=0;i<NST;i++){
      StView& w=v[i];
      if(w.scr==V_CONFIRM&&!st[i].running()&&!st[i].hasUser()) w=StView();
      if(w.scr==V_CONFIRM&&now-lastInput>MENU_TIMEOUT_MS) w.scr=st[i].running()?V_EX:w.back;   // onay unutulursa set devam eder
      if(st[i].running()&&w.scr!=V_CONFIRM) w.scr=V_EX;                                         // seri komutla baslayan set de gorunur
    }
    if(now-lastDraw<200)return;
    lastDraw=now; screen[0]=0;
#if ENABLE_OLED
    if(oledOk)display.clearDisplay();
#endif
    if(!st[sel].hasUser()) drawWelcome();
    else switch(v[sel].scr){
      case V_MAIN:    drawMain(); break;
      case V_LIST:    drawList(); break;
      case V_EX:      drawEx(now); break;
      case V_CONFIRM: drawConfirm(); break;
    }
    if(now<toastUntil){
#if ENABLE_OLED
      if(oledOk){display.fillRect(0,52,128,12,SSD1306_BLACK);display.drawRect(0,52,128,12,SSD1306_WHITE);}
#endif
      line(toast,2,54);
    }
#if ENABLE_OLED
    if(oledOk)display.display();
#endif
  }
};
