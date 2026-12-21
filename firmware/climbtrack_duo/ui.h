#pragma once
// Ortak OLED (Adafruit_SSD1306) + joystick arayuzu. Iki istasyon tek ekranda.
// Bloklamaz: ekran 200 ms'de bir cizilir; menude gezinmek hicbir istasyonun olcumunu durdurmaz
// (olcum ultrasonic.h + station.h icinde, arayuzden bagimsiz akar).
//
// GENEL BAKIS: ekran ikiye bolunur (sol IST1, sag IST2). Joystick SAG/SOL = istasyon sec (secili baslik ters renkli).
//   RFID karti daima SECILI istasyona atanir. BAS = secili istasyonun menusu.
// MENU: YUKARI/ASAGI satir, SAG/SOL deger, BAS = islem / sonraki satir.
//   Kalibrasyon satirinda BAS = o anki olcumu kalibrasyon degeri olarak al.
#include <Arduino.h>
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

enum MenuRow : uint8_t { MR_USER, MR_EX, MR_TARGET, MR_REST, MR_CAL_A, MR_CAL_B, MR_ACTION, MR_BACK, MR_COUNT };

struct Ui {
  bool oledOk=false, inMenu=false;
  uint8_t sel=0, row=MR_ACTION, top=0;
  uint32_t lastDraw=0, lastInput=0, toastUntil=0;
  char toast[24]="";
  char screen[400]="";   // son cizilen metin (testler ve seri hata ayiklama icin)

  void begin(){
#if ENABLE_OLED
    Wire.begin();                           // kart tanimindaki SDA/SCL (arkadasin kodu gibi)
    Wire.setClock(400000);                  // 1 KB tampon ~25 ms'de gonderilir
    oledOk=display.begin(SSD1306_SWITCHCAPVCC,OLED_ADDR);
    Serial.printf("{\"type\":\"info\",\"msg\":\"OLED %s\"}\n",oledOk?"OK":"NOT FOUND (0x3C) - continuing without display");
    if(oledOk){display.setTextWrap(false);display.clearDisplay();display.setTextColor(SSD1306_WHITE);display.setTextSize(2);display.setCursor(10,6);display.print("ClimbTrack");display.setTextSize(1);display.setCursor(30,36);display.print("2 istasyon");display.display();}
#endif
  }
  void say(const char* m,uint32_t now,uint32_t ms=1800){strncpy(toast,m,23);toast[23]=0;toastUntil=now+ms;}

  // ---- joystick olaylari ----
  void onJoy(JoyEv e,uint32_t now){
    if(e==JOY_NONE)return;
    lastInput=now;
    if(!inMenu){
      if(e==JOY_LEFT||e==JOY_RIGHT){ if(NST>1){sel=sel?0:1;} char m[24];snprintf(m,24,"IST%u secildi",sel+1);say(m,now,900); }
      else if(e==JOY_PRESS){ inMenu=true; row=st[sel].hasUser()?MR_ACTION:MR_USER; top=row>4?row-4:0; }
      return;
    }
    Station& s=st[sel];
    bool locked=s.running()&&row!=MR_ACTION&&row!=MR_BACK;
    switch(e){
      case JOY_UP:   row=(row+MR_COUNT-1)%MR_COUNT; break;
      case JOY_DOWN: row=(row+1)%MR_COUNT; break;
      case JOY_LEFT: case JOY_RIGHT:
        if(locked){say("Set suruyor: kilitli",now);break;}
        adjust(s,e==JOY_RIGHT?1:-1,now); break;
      case JOY_PRESS: press(s,now,locked); break;
      default: break;
    }
    if(row<top)top=row;
    if(row>top+4)top=row-4;
  }
  void adjust(Station& s,int dir,uint32_t now){
    char m[24]="";
    switch(row){
      case MR_USER:{
        // Joystick ile kullanici: "-" (cikis), U01..U09. Kart ile gelen kullanici da listede gorunur.
        int n=0; if(strlen(s.user)==3&&s.user[0]=='U'&&isdigit((unsigned char)s.user[1])&&isdigit((unsigned char)s.user[2]))n=(s.user[1]-'0')*10+(s.user[2]-'0');
        n+=dir; if(n<0)n=9; if(n>9)n=0;
        if(n==0){s.logout();snprintf(m,24,"IST%u cikis",s.id);}
        else {char u[4];snprintf(u,4,"U%02d",n); if(assignUser(sel,u,"","",false))snprintf(m,24,"IST%u -> %s",s.id,u);}
        break;}
      case MR_EX: { int e=(s.ex+EX_COUNT+dir)%EX_COUNT; s.setExercise(e); snprintf(m,24,"%s",exLabel(e)); break; }
      case MR_TARGET:{
        float step=exIsReps(s.ex)?1:5, mx=exIsReps(s.ex)?100:600;
        float v=s.target[s.ex]+dir*step; if(v<1)v=1; if(v>mx)v=mx; s.target[s.ex]=v; snprintf(m,24,"hedef %.0f",v); break;}
      case MR_REST:{ float v=s.restPlan+15*dir; if(v<0)v=0; if(v>600)v=600; s.restPlan=v; snprintf(m,24,"dinlenme %.0fs",v); break;}
      case MR_CAL_A: case MR_CAL_B:{
        Calib c=s.cal[s.ex]; float& f=row==MR_CAL_A?c.a:c.b; f+=dir;
        if(calibValid(s.ex,c)){s.cal[s.ex]=c;snprintf(m,24,"kal %.0f/%.0f",c.a,c.b);} else snprintf(m,24,"gecersiz kal.");
        break;}
      default: break;
    }
    if(m[0]){say(m,now,1200);Serial.printf("{\"type\":\"ui\",\"station_id\":%u,\"msg\":\"%s\"}\n",s.id,m);}
  }
  void press(Station& s,uint32_t now,bool locked){
    char m[24]="";
    if(row==MR_ACTION){
      if(s.running()){ extern void stopStation(uint8_t,uint32_t); stopStation(sel,now); inMenu=false; return; }
      if(!s.hasUser()){say("Once kart/kullanici",now);bz.play(SND_ERROR,0,1,now);return;}
      extern void startStation(uint8_t,uint32_t); startStation(sel,now); inMenu=false; return;
    }
    if(row==MR_BACK){inMenu=false;return;}
    if(locked){say("Set suruyor: kilitli",now);return;}
    if((row==MR_CAL_A||row==MR_CAL_B)){
      if(!s.sensorOk(now)||s.dist<2){say("Sensor olcum yok",now);bz.play(SND_ERROR,0,1,now);return;}
      Calib c=s.cal[s.ex]; (row==MR_CAL_A?c.a:c.b)=s.dist;
      if(calibValid(s.ex,c)){s.cal[s.ex]=c;snprintf(m,24,"olculdu %.1f",s.dist);say(m,now);bz.play(SND_CARD,s.id,1,now);
        Serial.printf("{\"type\":\"ui\",\"station_id\":%u,\"msg\":\"cal %.1f %.1f\"}\n",s.id,c.a,c.b);}
      else say("gecersiz kal.",now);
      return;
    }
    row=(row+1)%MR_COUNT; if(row>top+4)top=row-4;
  }

  // ---- cizim ----
  void line(const char* t,int x,int y,int size=1,bool inv=false){
    size_t L=strlen(screen); snprintf(screen+L,sizeof(screen)-L,"%s|",t);
#if ENABLE_OLED
    if(!oledOk)return;
    display.setTextSize(size);
    if(inv){display.fillRect(x,y,64,9,SSD1306_WHITE);display.setTextColor(SSD1306_BLACK);} else display.setTextColor(SSD1306_WHITE);
    display.setCursor(x+(inv?1:0),y+(inv?1:0)); display.print(t);
    display.setTextColor(SSD1306_WHITE);
#else
    (void)x;(void)y;(void)size;(void)inv;
#endif
  }
  void column(uint8_t i,int x,uint32_t now){
    Station& s=st[i]; char b[24];
    snprintf(b,sizeof b,"%u%c%.8s",s.id,sel==i?'>':' ',s.hasUser()?s.user:"bos"); line(b,x,0,1,sel==i);
    line(exLabel(s.ex),x,11);
    if(s.running()){
      if(exIsReps(s.ex)) snprintf(b,sizeof b,"%u",s.motion.full);
      else snprintf(b,sizeof b,"%.1f",s.motion.currentHoldMs(now)/1000.0f);
      line(b,x,21,2);
      if(!s.motion.armed) snprintf(b,sizeof b,"BASLA POZ");
      else if(exIsReps(s.ex)) snprintf(b,sizeof b,"/%.0f y%u",s.target[s.ex],s.motion.half);
      else snprintf(b,sizeof b,"%s/%.0f",s.motion.holding?"TUT":"---",s.target[s.ex]);
      line(b,x,39);
    } else if(s.state==ST_REST){
      int left=(int)s.restPlan-(int)s.restSeconds(now);
      snprintf(b,sizeof b,"%.0fs",s.restSeconds(now)); line(b,x,21,2);
      snprintf(b,sizeof b,left>0?"DIN -%d":"DIN +%d",left>0?left:-left); line(b,x,39);
    } else {
      line(s.hasUser()?"HAZIR":"KART OKUT",x,24); line("",x,39);
    }
    if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"%.1fcm",s.dist); else snprintf(b,sizeof b,"SENSOR YOK");
    line(b,x,52);
  }
  void drawMenu(uint32_t now){
    Station& s=st[sel]; char b[32];
    snprintf(b,sizeof b,"IST%u %.10s %s",s.id,s.hasUser()?s.user:"-",s.running()?"[SET]":""); line(b,0,0);
    for(uint8_t k=0;k<5;k++){
      uint8_t r=top+k; if(r>=MR_COUNT)break;
      const char* c=row==r?">":" "; bool lk=s.running()&&r!=MR_ACTION&&r!=MR_BACK;
      switch(r){
        case MR_USER:   snprintf(b,sizeof b,"%sKullanici %.6s %.8s",c,s.hasUser()?s.user:"-",s.name);break;
        case MR_EX:     snprintf(b,sizeof b,"%sEgzersiz  %s",c,exLabel(s.ex));break;
        case MR_TARGET: snprintf(b,sizeof b,"%sHedef     %.0f %s",c,s.target[s.ex],exIsReps(s.ex)?"tkr":"sn");break;
        case MR_REST:   snprintf(b,sizeof b,"%sDinl.plan %.0f sn",c,s.restPlan);break;
        case MR_CAL_A:  snprintf(b,sizeof b,"%s%s %.0f (olc)",c,exIsReps(s.ex)?"Kal UST":"Kal MIN",s.cal[s.ex].a);break;
        case MR_CAL_B:  snprintf(b,sizeof b,"%s%s %.0f (olc)",c,exIsReps(s.ex)?"Kal ALT":"Kal MAX",s.cal[s.ex].b);break;
        case MR_ACTION: snprintf(b,sizeof b,"%s[ %s ]",c,s.running()?"SET BITIR":"SET BASLAT");break;
        default:        snprintf(b,sizeof b,"%s< Geri",c);break;
      }
      if(lk&&row==r){size_t L=strlen(b);snprintf(b+L,sizeof(b)-L," *");}
      line(b,0,10+k*9);
    }
    if(s.sensorOk(now)&&s.dist>=2) snprintf(b,sizeof b,"olcum %.1f cm",s.dist); else snprintf(b,sizeof b,"olcum: SENSOR YOK");
    line(b,0,56);
  }
  void update(uint32_t now){
    if(inMenu&&now-lastInput>MENU_TIMEOUT_MS)inMenu=false;
    if(now-lastDraw<200)return;
    lastDraw=now; screen[0]=0;
#if ENABLE_OLED
    if(oledOk)display.clearDisplay();
#endif
    if(inMenu) drawMenu(now);
    else {
      column(0,0,now);
      if(NST>1) column(1,65,now);
      else line("2.sensor kapali",66,24);
#if ENABLE_OLED
      if(oledOk)display.drawLine(63,0,63,63,SSD1306_WHITE);
#endif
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
