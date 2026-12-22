#pragma once
// Ortak OLED (Adafruit_SSD1306) + joystick arayuzu.
// Bloklamaz: ekran 200 ms'de bir cizilir; menude gezinmek hicbir istasyonun olcumunu durdurmaz.
//
// EKRAN AKISI:
//   0 kullanici  -> SCR_WELCOME     (ClimbTrack / Scan RFID card...)
//   1 kullanici  -> SCR_SINGLE_MENU -> SCR_SINGLE_WORK -> SCR_WORK_POPUP (Finish / Cancel / Continue)
//                                   -> SCR_SINGLE_LAST
//   2 kullanici  -> SCR_COMP_MENU   -> SCR_COMP_WORK   -> SCR_WORK_POPUP (Finish / Cancel / Continue)
//                                   -> SCR_COMP_RESULT (Winner / Tie)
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
bool assignUser(uint8_t idx,const char* user,const char* name,const char* uid,bool fromCard);
void startStation(uint8_t idx,uint32_t now);
void stopStation(uint8_t idx,uint32_t now);
void cancelStation(uint8_t idx,uint32_t now);
void startRace(uint32_t now);
void finishRace(uint32_t now);
void cancelRace(uint32_t now);

enum UiScreen : uint8_t {
  SCR_WELCOME,
  SCR_SINGLE_MENU,
  SCR_SINGLE_WORK,
  SCR_SINGLE_LAST,
  SCR_COMP_MENU,
  SCR_COMP_WORK,
  SCR_COMP_RESULT,
  SCR_WORK_POPUP
};
enum SingleMenuRow : uint8_t { SM_EX, SM_TARGET, SM_START, SM_LAST, SM_LOGOUT, SM_REST, SM_CAL_A, SM_CAL_B, SM_COUNT };
enum CompMenuRow : uint8_t { CM_EX, CM_TARGET, CM_START, CM_OUT1, CM_OUT2, CM_OUTALL, CM_COUNT };
enum PopupRow : uint8_t { PR_FINISH, PR_CANCEL, PR_CONTINUE, PR_COUNT };

struct RaceResult {
  bool has=false;
  uint8_t ex=EX_PUSHUP;
  char name[2][21]={"",""};
  float score[2]={0,0};
  float target=0;
  float durS[2]={0,0};
  int8_t winner=-1;   // 0=st1, 1=st2, -1=tie
};

inline const char* dispName(const Station& s){
  return s.name[0]?s.name:(s.user[0]?s.user:"-");
}

struct Ui {
  bool oledOk=false;
  UiScreen scr=SCR_WELCOME;
  uint8_t sel=0, prevUsers=0;
  uint8_t sRow=SM_EX, sTop=0;
  uint8_t cRow=CM_START, cTop=0;
  uint8_t pRow=PR_FINISH;
  RaceResult race;
  uint32_t lastOfferId[2]={0,0};
  uint32_t lastDraw=0, lastInput=0, toastUntil=0;
  char toast[24]="";
  char screen[480]="";   // son cizilen metin (testler ve seri hata ayiklama icin)

  void begin(){
#if ENABLE_OLED
    Wire.begin();                           // kart tanimindaki SDA/SCL (arkadasin kodu gibi)
    Wire.setClock(400000);                  // 1 KB tampon ~25 ms'de gonderilir
    oledOk=display.begin(SSD1306_SWITCHCAPVCC,OLED_ADDR);
    Serial.printf("{\"type\":\"info\",\"msg\":\"OLED %s\"}\n",oledOk?"OK":"NOT FOUND (0x3C) - continuing without display");
    if(oledOk){
      display.setTextWrap(false);
      display.clearDisplay();
      display.setTextColor(SSD1306_WHITE);
      display.setTextSize(2);
      display.setCursor(4,10);
      display.print("ClimbTrack");
      display.drawLine(0,31,127,31,SSD1306_WHITE);
      display.setTextSize(1);
      display.setCursor(14,39);
      display.print("Scan RFID card...");
      display.setCursor(18,54);
      display.print("Waiting for user");
      display.display();
    }
#endif
  }
  void say(const char* m,uint32_t now,uint32_t ms=1800){strncpy(toast,m,23);toast[23]=0;toastUntil=now+ms;}

  void setRaceResult(uint8_t ex,const char* n0,float s0,float d0,const char* n1,float s1,float d1,float tgt){
    race.has=true; race.ex=ex; race.target=tgt;
    strncpy(race.name[0],n0?n0:"P1",20); race.name[0][20]=0;
    strncpy(race.name[1],n1?n1:"P2",20); race.name[1][20]=0;
    race.score[0]=s0; race.score[1]=s1; race.durS[0]=d0; race.durS[1]=d1;
    if(s0>s1+0.01f) race.winner=0;
    else if(s1>s0+0.01f) race.winner=1;
    else race.winner=-1;
  }

  uint8_t userCount()const{
    uint8_t u=0;
    if(st[0].hasUser())++u;
    if(NST>1&&st[1].hasUser())++u;
    return u;
  }

  // Kullanici sayisina ve aktif set durumuna gore ekrani otomatik ayarlar.
  void syncMode(uint32_t now){
    (void)now;
    uint8_t u=userCount();
    if(u==0){
      scr=SCR_WELCOME; sel=0; prevUsers=0; return;
    }
    if(u==1){
      uint8_t idx=st[0].hasUser()?0:1;
      sel=idx;
      if(st[idx].running()){
        if(scr!=SCR_WORK_POPUP) scr=SCR_SINGLE_WORK;
      } else if(scr==SCR_SINGLE_LAST && prevUsers==1){
        // son sonuc ekraninda kal
      } else if(scr==SCR_SINGLE_MENU && prevUsers==1){
        // mevcut secili menü satirini koru
      } else {
        scr=SCR_SINGLE_MENU; sRow=SM_EX; sTop=0;
      }
      prevUsers=1;
      return;
    }
    // u == 2 (Competition / VS mode)
    if(prevUsers<2 && !st[0].running() && !st[1].running()){
      st[1].setExercise(st[0].ex);
      st[1].target[st[1].ex]=st[0].target[st[0].ex];
      cRow=CM_START; cTop=0;
    }
    if(st[0].running()||st[1].running()){
      if(scr!=SCR_WORK_POPUP) scr=SCR_COMP_WORK;
    } else if(scr==SCR_COMP_RESULT && prevUsers==2){
      // yarisma sonuc ekraninda kal
    } else if(scr==SCR_COMP_MENU && prevUsers==2){
      // mevcut secili satir korunsun
    } else {
      scr=SCR_COMP_MENU;
      if(prevUsers<2){cRow=CM_START;cTop=0;}
    }
    prevUsers=2;
  }

  // ---- joystick olaylari ----
  void onJoy(JoyEv e,uint32_t now){
    if(e==JOY_NONE)return;
    lastInput=now;
    if(scr==SCR_SINGLE_MENU && !st[sel].running() && planOffer(sel) && (e==JOY_RIGHT||e==JOY_LEFT)){
      if(e==JOY_RIGHT){ planAccept(sel); say("Offer accepted",now,1400); }
      else { planReject(sel); say("Offer rejected",now,1400); }
      return;
    }
    switch(scr){
      case SCR_WELCOME:
        if(e==JOY_PRESS) say("Scan RFID card",now,1200);
        break;
      case SCR_SINGLE_MENU:
        onSingleMenu(e,now);
        break;
      case SCR_SINGLE_WORK:
      case SCR_COMP_WORK:
        if(e==JOY_PRESS){ pRow=PR_FINISH; scr=SCR_WORK_POPUP; }
        break;
      case SCR_WORK_POPUP:
        onPopup(e,now);
        break;
      case SCR_SINGLE_LAST:
        if(e==JOY_PRESS){ scr=SCR_SINGLE_MENU; }
        break;
      case SCR_COMP_MENU:
        onCompMenu(e,now);
        break;
      case SCR_COMP_RESULT:
        if(e==JOY_PRESS){ scr=SCR_COMP_MENU; }
        break;
    }
  }

  void onSingleMenu(JoyEv e,uint32_t now){
    Station& s=st[sel];
    switch(e){
      case JOY_UP:   sRow=(sRow+SM_COUNT-1)%SM_COUNT; break;
      case JOY_DOWN: sRow=(sRow+1)%SM_COUNT; break;
      case JOY_LEFT: case JOY_RIGHT: adjustSingle(s,e==JOY_RIGHT?1:-1,now); break;
      case JOY_PRESS: pressSingle(s,now); break;
      default: break;
    }
    if(sRow<sTop)sTop=sRow;
    if(sRow>sTop+4)sTop=sRow-4;
  }

  void adjustSingle(Station& s,int dir,uint32_t now){
    char m[24]="";
    switch(sRow){
      case SM_EX:{
        int e=(s.ex+EX_COUNT+dir)%EX_COUNT;
        s.setExercise(e);
        snprintf(m,24,"%s",exLabel(e));
        break;
      }
      case SM_TARGET:{
        float step=exIsReps(s.ex)?1:5, mx=exIsReps(s.ex)?100:600;
        float v=s.target[s.ex]+dir*step; if(v<1)v=1; if(v>mx)v=mx; s.target[s.ex]=v;
        snprintf(m,24,"Target %.0f",v);
        break;
      }
      case SM_REST:{
        float v=s.restPlan+15*dir; if(v<0)v=0; if(v>600)v=600; s.restPlan=v;
        snprintf(m,24,"Rest %.0fs",v);
        break;
      }
      case SM_CAL_A: case SM_CAL_B:{
        Calib c=s.cal[s.ex]; float& f=sRow==SM_CAL_A?c.a:c.b; f+=dir;
        if(calibValid(s.ex,c)){s.cal[s.ex]=c;snprintf(m,24,"Cal %.0f/%.0f",c.a,c.b);}
        else snprintf(m,24,"Invalid cal");
        break;
      }
      default: break;
    }
    if(m[0]){say(m,now,1100);Serial.printf("{\"type\":\"ui\",\"station_id\":%u,\"msg\":\"%s\"}\n",s.id,m);}
  }

  void pressSingle(Station& s,uint32_t now){
    char m[24]="";
    switch(sRow){
      case SM_EX:
        adjustSingle(s,1,now);
        break;
      case SM_START:
        startStation(sel,now);
        if(s.running()) scr=SCR_SINGLE_WORK;
        break;
      case SM_LAST:
        scr=SCR_SINGLE_LAST;
        break;
      case SM_LOGOUT:
        s.logout();
        say("Logged out",now,1200);
        syncMode(now);
        break;
      case SM_CAL_A: case SM_CAL_B:{
        if(!s.sensorOk(now)||s.dist<2){say("No sensor echo",now);bz.play(SND_ERROR,0,1,now);return;}
        Calib c=s.cal[s.ex]; (sRow==SM_CAL_A?c.a:c.b)=s.dist;
        if(calibValid(s.ex,c)){
          s.cal[s.ex]=c; snprintf(m,24,"Set %.1fcm",s.dist); say(m,now); bz.play(SND_CARD,s.id,1,now);
          Serial.printf("{\"type\":\"ui\",\"station_id\":%u,\"msg\":\"cal %.1f %.1f\"}\n",s.id,c.a,c.b);
        } else say("Invalid cal",now);
        break;
      }
      default:
        sRow=(sRow+1)%SM_COUNT;
        break;
    }
  }

  void onCompMenu(JoyEv e,uint32_t now){
    switch(e){
      case JOY_UP:   cRow=(cRow+CM_COUNT-1)%CM_COUNT; break;
      case JOY_DOWN: cRow=(cRow+1)%CM_COUNT; break;
      case JOY_LEFT: case JOY_RIGHT: adjustComp(e==JOY_RIGHT?1:-1,now); break;
      case JOY_PRESS: pressComp(now); break;
      default: break;
    }
    if(cRow<cTop)cTop=cRow;
    if(cRow>cTop+4)cTop=cRow-4;
  }

  void adjustComp(int dir,uint32_t now){
    char m[24]="";
    if(cRow==CM_EX){
      int e=(st[0].ex+EX_COUNT+dir)%EX_COUNT;
      st[0].setExercise(e);
      st[1].setExercise(e);
      st[1].target[e]=st[0].target[e];
      snprintf(m,24,"VS: %s",exLabel(e));
    } else if(cRow==CM_TARGET){
      float step=exIsReps(st[0].ex)?1:5, mx=exIsReps(st[0].ex)?100:600;
      float v=st[0].target[st[0].ex]+dir*step; if(v<1)v=1; if(v>mx)v=mx;
      st[0].target[st[0].ex]=v;
      st[1].target[st[1].ex]=v;
      snprintf(m,24,"Target %.0f",v);
    }
    if(m[0]){say(m,now,1100);Serial.printf("{\"type\":\"ui\",\"station_id\":1,\"msg\":\"%s\"}\n",m);}
  }

  void pressComp(uint32_t now){
    switch(cRow){
      case CM_EX:     adjustComp(1,now); break;
      case CM_START:  startRace(now); if(st[0].running()||st[1].running()) scr=SCR_COMP_WORK; break;
      case CM_OUT1:   st[0].logout(); syncMode(now); break;
      case CM_OUT2:   st[1].logout(); syncMode(now); break;
      case CM_OUTALL: st[0].logout(); st[1].logout(); syncMode(now); break;
      default:        cRow=(cRow+1)%CM_COUNT; break;
    }
  }

  void onPopup(JoyEv e,uint32_t now){
    switch(e){
      case JOY_UP:   pRow=(pRow+PR_COUNT-1)%PR_COUNT; break;
      case JOY_DOWN: pRow=(pRow+1)%PR_COUNT; break;
      case JOY_PRESS:{
        bool comp=(userCount()==2);
        if(pRow==PR_FINISH){
          if(comp){ finishRace(now); scr=SCR_COMP_RESULT; }
          else { stopStation(sel,now); scr=SCR_SINGLE_LAST; }
        } else if(pRow==PR_CANCEL){
          if(comp){ cancelRace(now); scr=SCR_COMP_MENU; }
          else { cancelStation(sel,now); scr=SCR_SINGLE_MENU; }
        } else {
          scr=comp?SCR_COMP_WORK:SCR_SINGLE_WORK;
        }
        break;
      }
      default: break;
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

  void drawWelcome(){
    line("ClimbTrack",4,10,2);
#if ENABLE_OLED
    if(oledOk)display.drawLine(0,31,127,31,SSD1306_WHITE);
#endif
    line("Scan RFID card...",14,39);
#if ENABLE_WIFI
    line(netConnected()?"WiFi: CONNECTED":"WiFi: connecting...",8,54);
#else
    line("Waiting for user",18,54);
#endif
  }

  void drawOffer(const PlanOffer& o){
    char b[32];
    snprintf(b,sizeof b,"IST%u %.11s",sel+1,o.user); line(b,0,0,1,true,128);
    line(o.kind=='P'?"NEW PROGRAM":"NEW TARGET",0,12);
    snprintf(b,sizeof b,"%s %.0f %s",exLabel(o.ex),o.target,exIsReps(o.ex)?"rep":"s"); line(b,0,24);
    snprintf(b,sizeof b,"Rest %.0fs  %u/%u",o.rest,o.setNo,o.setTotal); line(b,0,36);
    line("RIGHT:OK  LEFT:NO",0,54);
  }

  void drawSingleMenu(uint32_t now){
    Station& s=st[sel]; char b[32];
    snprintf(b,sizeof b,"User: %.14s",dispName(s));
    line(b,0,0,1,true,128);
    for(uint8_t k=0;k<5;k++){
      uint8_t r=sTop+k; if(r>=SM_COUNT)break;
      const char* c=sRow==r?">":" ";
      switch(r){
        case SM_EX:     snprintf(b,sizeof b,"%sExercise: %s",c,exLabel(s.ex)); break;
        case SM_TARGET: snprintf(b,sizeof b,"%sTarget:   %.0f %s",c,s.target[s.ex],exIsReps(s.ex)?"rep":"s"); break;
        case SM_START:  snprintf(b,sizeof b,"%s[ START ]",c); break;
        case SM_LAST:   snprintf(b,sizeof b,"%sLast Result",c); break;
        case SM_LOGOUT: snprintf(b,sizeof b,"%sLogout",c); break;
        case SM_REST:   snprintf(b,sizeof b,"%sRest:     %.0f s",c,s.restPlan); break;
        case SM_CAL_A:  snprintf(b,sizeof b,"%sCal %s: %.0fcm",c,exIsReps(s.ex)?"UP":"MIN",s.cal[s.ex].a); break;
        default:        snprintf(b,sizeof b,"%sCal %s: %.0fcm",c,exIsReps(s.ex)?"DN":"MAX",s.cal[s.ex].b); break;
      }
      line(b,0,12+k*9);
    }
    if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"%.0fcm | 2nd card=VS",s.dist);
    else snprintf(b,sizeof b,"NO SENS | 2nd=VS");
    line(b,0,56);
  }

  void drawSingleWork(uint32_t now){
    Station& s=st[sel]; char b[32];
    snprintf(b,sizeof b,"%.11s | %s",dispName(s),exLabel(s.ex));
    line(b,0,0,1,true,128);
    if(exIsReps(s.ex)) snprintf(b,sizeof b,"%u",s.motion.full);
    else snprintf(b,sizeof b,"%.1f",s.motion.currentHoldMs(now)/1000.0f);
    line(b,40,16,3);
    if(!s.motion.armed && exIsReps(s.ex)) snprintf(b,sizeof b,"GET READY");
    else if(exIsReps(s.ex)){
      if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"/%.0f rep  %.0fcm",s.target[s.ex],s.dist);
      else snprintf(b,sizeof b,"/%.0f rep  NO SENS",s.target[s.ex]);
    } else {
      if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"%s/%.0fs %.0fcm",s.motion.holding?"HOLD":"---",s.target[s.ex],s.dist);
      else snprintf(b,sizeof b,"%s/%.0fs NO SENS",s.motion.holding?"HOLD":"---",s.target[s.ex]);
    }
    line(b,2,42);
    line("SW: Finish / Cancel",2,55);
  }

  void drawSingleLast(){
    Station& s=st[sel]; char b[32];
    line("=== Last Result ===",4,0);
#if ENABLE_OLED
    if(oledOk)display.drawLine(0,10,127,10,SSD1306_WHITE);
#endif
    if(!s.lastRes.has){
      line("No workouts yet.",12,28);
    } else {
      snprintf(b,sizeof b,"User: %.14s",dispName(s)); line(b,2,14);
      snprintf(b,sizeof b,"Ex:   %s",exLabel(s.lastRes.ex)); line(b,2,24);
      snprintf(b,sizeof b,"Done: %.1f / %.0f %s",s.lastRes.actual,s.lastRes.target,exIsReps(s.lastRes.ex)?"rep":"s"); line(b,2,34);
      snprintf(b,sizeof b,"Time: %.1fs %s",s.lastRes.durS,s.lastRes.valid?"OK":"INVAL"); line(b,2,44);
    }
    line("Press SW: Menu",16,56);
  }

  void drawCompMenu(uint32_t now){
    char b[32];
    snprintf(b,sizeof b,"%.7s",dispName(st[0])); line(b,0,0,1,true,54);
    line("VS",58,1);
    snprintf(b,sizeof b,"%.7s",dispName(st[1])); line(b,74,0,1,true,54);
    for(uint8_t k=0;k<5;k++){
      uint8_t r=cTop+k; if(r>=CM_COUNT)break;
      const char* c=cRow==r?">":" ";
      switch(r){
        case CM_EX:     snprintf(b,sizeof b,"%sExercise: %s",c,exLabel(st[0].ex)); break;
        case CM_TARGET: snprintf(b,sizeof b,"%sTarget:   %.0f %s",c,st[0].target[st[0].ex],exIsReps(st[0].ex)?"rep":"s"); break;
        case CM_START:  snprintf(b,sizeof b,"%s[ START RACE ]",c); break;
        case CM_OUT1:   snprintf(b,sizeof b,"%sLogout %.11s",c,dispName(st[0])); break;
        case CM_OUT2:   snprintf(b,sizeof b,"%sLogout %.11s",c,dispName(st[1])); break;
        default:        snprintf(b,sizeof b,"%sLogout Both",c); break;
      }
      line(b,0,12+k*9);
    }
    char d1[10],d2[10];
    if(st[0].sensorOk(now)&&st[0].dist>=2)snprintf(d1,sizeof d1,"%.0fcm",st[0].dist);else strcpy(d1,"--");
    if(st[1].sensorOk(now)&&st[1].dist>=2)snprintf(d2,sizeof d2,"%.0fcm",st[1].dist);else strcpy(d2,"--");
    snprintf(b,sizeof b,"S1:%s  S2:%s",d1,d2);
    line(b,0,56);
  }

  void compColumn(uint8_t i,int x,uint32_t now){
    Station& s=st[i]; char b[20];
    snprintf(b,sizeof b,"%.9s",dispName(s)); line(b,x,0,1,true,62);
    if(exIsReps(s.ex)) snprintf(b,sizeof b,"%u",s.motion.full);
    else snprintf(b,sizeof b,"%.1f",s.motion.currentHoldMs(now)/1000.0f);
    line(b,x+8,13,2);
    if(!s.motion.armed && exIsReps(s.ex)) snprintf(b,sizeof b,"READY");
    else if(exIsReps(s.ex)) snprintf(b,sizeof b,"/%.0f rep",s.target[s.ex]);
    else snprintf(b,sizeof b,"%s/%.0f",s.motion.holding?"HOLD":"---",s.target[s.ex]);
    line(b,x+2,32);
    if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"%.0fcm",s.dist);
    else snprintf(b,sizeof b,"NO ECHO");
    line(b,x+2,42);
  }

  void drawCompWork(uint32_t now){
    compColumn(0,0,now);
    compColumn(1,66,now);
#if ENABLE_OLED
    if(oledOk){display.drawLine(63,0,63,52,SSD1306_WHITE);display.drawLine(0,52,127,52,SSD1306_WHITE);}
#endif
    char b[28];
    snprintf(b,sizeof b,"VS %s | SW:End",exLabel(st[0].ex));
    line(b,4,55);
  }

  void drawCompResult(){
    char b[28];
    if(race.winner==0) snprintf(b,sizeof b,"WINNER: %.12s!",race.name[0]);
    else if(race.winner==1) snprintf(b,sizeof b,"WINNER: %.12s!",race.name[1]);
    else snprintf(b,sizeof b,"TIE / DRAW!");
    line(b,0,0,1,true,128);
    for(uint8_t i=0;i<2;i++){
      int x=i?66:2;
      snprintf(b,sizeof b,"%.9s",race.name[i]); line(b,x,14);
      snprintf(b,sizeof b,exIsReps(race.ex)?"%.0f":"%.1f",race.score[i]); line(b,x+6,25,2);
      snprintf(b,sizeof b,"%.1fs",race.durS[i]); line(b,x+2,43);
    }
#if ENABLE_OLED
    if(oledOk){display.drawLine(63,12,63,52,SSD1306_WHITE);display.drawLine(0,52,127,52,SSD1306_WHITE);}
#endif
    line("Press SW: Menu",18,55);
  }

  void drawPopup(){
#if ENABLE_OLED
    if(oledOk){
      display.fillRect(8,10,112,44,SSD1306_BLACK);
      display.drawRect(8,10,112,44,SSD1306_WHITE);
      display.drawLine(8,22,119,22,SSD1306_WHITE);
    }
#endif
    line("Workout Active",20,13);
    const char* items[PR_COUNT]={"Finish & Save","Cancel (NoSave)","Continue"};
    for(uint8_t i=0;i<PR_COUNT;i++){
      char b[24];
      snprintf(b,sizeof b,"%s%s",pRow==i?"> ":"  ",items[i]);
      line(b,13,25+i*9);
    }
  }

  void update(uint32_t now){
    for(uint8_t i=0;i<NST;i++){
      const PlanOffer* o=planOffer(i);
      if(o && o->id!=lastOfferId[i]){ lastOfferId[i]=o->id; bz.play(SND_CARD,i+1,1,now); }
    }
    if(scr==SCR_WORK_POPUP && now-lastInput>MENU_TIMEOUT_MS){
      scr=(userCount()==2)?SCR_COMP_WORK:SCR_SINGLE_WORK;
    }
    if(now-lastDraw<200)return;
    lastDraw=now; screen[0]=0;
#if ENABLE_OLED
    if(oledOk)display.clearDisplay();
#endif
    switch(scr){
      case SCR_WELCOME:     drawWelcome(); break;
      case SCR_SINGLE_MENU:
        if(!st[sel].running() && planOffer(sel)) drawOffer(*planOffer(sel));
        else drawSingleMenu(now);
        break;
      case SCR_SINGLE_WORK: drawSingleWork(now); break;
      case SCR_SINGLE_LAST: drawSingleLast(); break;
      case SCR_COMP_MENU:   drawCompMenu(now); break;
      case SCR_COMP_WORK:   drawCompWork(now); break;
      case SCR_COMP_RESULT: drawCompResult(); break;
      case SCR_WORK_POPUP:
        if(userCount()==2) drawCompWork(now); else drawSingleWork(now);
        drawPopup();
        break;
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
