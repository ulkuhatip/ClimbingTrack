// ClimbTrack Duo - AI-Powered Motion Analysis and Remote Training System
// Tek ESP32 (Deneyap Kart / 1A v1, ESP32-WROVER-E), iki HC-SR04 = iki bagimsiz antrenman istasyonu.
// Ortak: RFID (RC522), OLED (SSD1306, Adafruit), joystick, buzzer. Pinler: config.h ve PIN_TABLOSU.md.
// Arkadasin calisan sinav kodu (firmware/arkadas_orijinal) temel alindi; delay() ve pulseIn() kaldirildi,
// her sey millis() tabanli durum makineleriyle calisir.
//
// Cikti: USB seri (115200) uzerinden satir basina bir JSON mesaji:
//   hello | live (anlik olcum, istasyon basina 5 Hz) | set (tamamlanan set) | event (user/start/cancel/logout) | rfid | ack | info
// Girdi: satir komutlari, ornek "S1 EX squat", "S2 START", "CARD 1 62685B51 U01 User 1",
//        "PROG 1 U01 7 pushup:3:12:90 squat:3:15:90 plank:3:45:60 hang:3:15:120" (antrenorun onayladigi program). HELP ile liste.
//
// Iki sporcu ayni anda: her RFID girisi bos istasyona atanir; OLED'de SAG/SOL ile secili kullanici degisir.
// Ayni kart tekrar okutulunca o kullanici cikis yapar (set suruyorsa onay sorulur). Cikis olayi PC'de seansi kapatir.
//
// SINIRLAMA: Tek ultrasonik sensor eklem acisini, vucut formunu ya da hangboard yukunu olcemez.
// Masada el/karton ile yapilan hareket SIMULASYONDUR; gercek sporcu olcumu olarak sunulmaz.
#include "config.h"
#include <Wire.h>
#include "motion.h"
#include "station.h"
#include "ultrasonic.h"
#include "buzzer.h"
#include "joystick.h"
#include "rfid_reader.h"
#include "net.h"
#include "plan_link.h"   // antrenman plani onerileri (KOMUT_PROTOKOLU.md)
#include "ui.h"

#define FW_VERSION "climbtrack-duo 1.1"
#define LOGOUT_GUARD_MS 4000   // giristen sonra bu sure icinde ayni kart okunursa cikis sayilmaz (kart okuyucuda kaldi)
#if ENABLE_STATION2
const uint8_t NST=2;
#else
const uint8_t NST=1;
#endif

char g_bootId[5]="0000";
Station st[2];
Ultrasonic us;
Buzzer bz;
JoyDecoder joy;
Ui ui;
static char pendingCard[2][21]={"",""}; static uint32_t pendingAt[2]={0,0};

void emitJson(const char* json,bool important){
  Serial.println(json);
  netEnqueue(json,important);
}
static void ack(int stn,const char* cmd,bool ok,const char* msg){
  char b[200];
  snprintf(b,sizeof b,"{\"type\":\"ack\",\"station_id\":%d,\"cmd\":\"%s\",\"ok\":%s,\"msg\":\"%s\"}",stn,cmd,ok?"true":"false",msg);
  emitJson(b,false);
}

// ---- istasyon islemleri (seri komut, joystick ve Wi-Fi ayni fonksiyonlari kullanir) ----
void startStation(uint8_t i,uint32_t now){
  Station& s=st[i];
  if(!s.start(now)){ui.say(s.hasUser()?"SET ZATEN SURUYOR":"ONCE KART OKUTUN",now);bz.play(SND_ERROR,0,1,now);return;}
  char m[24];snprintf(m,24,"IST%u SET %u BASLADI",s.id,(unsigned)s.done[s.ex]+1);ui.say(m,now,900);
  bz.play(SND_START,s.id,2,now);
}
void stopStation(uint8_t i,uint32_t now){
  Station& s=st[i]; bool valid; float act;
  if(!s.stop(now,valid,act))return;
  char m[24];
  if(valid)snprintf(m,24,s.exDone(s.ex)?"%s TAMAMLANDI":"SET KAYDEDILDI",exTitle(s.ex));
  else snprintf(m,24,"GECERSIZ OLCUM");
  ui.say(m,now);
  bz.play(!valid?SND_INVALID:s.exDone(s.ex)?SND_EX_DONE:SND_STOP,s.id,3,now);
}
void cancelStation(uint8_t i,uint32_t now){
  Station& s=st[i];
  if(!s.cancel(now))return;
  ui.say("SET IPTAL",now);
  bz.play(SND_INVALID,s.id,2,now);
}
// Cikis: oturum kapanir (PC seansi kaydeder ve antrenor icin yeni AI programi hazirlar). Diger istasyon etkilenmez.
void logoutStation(uint8_t i,uint32_t now){
  Station& s=st[i];
  if(!s.hasUser()||s.running())return;
  char m[24];snprintf(m,24,"%.12s CIKIS",dispName(s));
  s.logout();
  ui.say(m,now,1500);
  bz.play(SND_LOGOUT,s.id,3,now);
  ui.syncMode(now);
}
// Ayni kullanici ayni anda iki istasyonda olamaz (kayitlar karismasin).
bool assignUser(uint8_t idx,const char* user,const char* name,const char* uid,bool fromCard){
  uint32_t now=millis(); Station& s=st[idx]; char m[24];
  if(s.hasUser()&&!strcmp(s.user,user)){           // ayni kullanici zaten burada (ornek: PC'nin kart cevabi): yalnizca isim
    if(name&&name[0]&&safeName(name)){strncpy(s.name,name,20);s.name[20]=0;}
    return true;
  }
  if(s.running()){ui.say("SET SURUYOR",now);bz.play(SND_ERROR,0,1,now);return false;}
  for(uint8_t j=0;j<NST;j++){
    if(j==idx||strcmp(st[j].user,user)!=0)continue;
    if(st[j].running()){snprintf(m,24,"%.8s IST%u'DE",user,st[j].id);ui.say(m,now);bz.play(SND_ERROR,0,1,now);
      char b[160];snprintf(b,sizeof b,"{\"type\":\"error\",\"station_id\":%u,\"msg\":\"user %s busy on station %u\"}",s.id,user,st[j].id);emitJson(b,true);return false;}
    st[j].logout();   // bosta ise diger istasyondan alinir
  }
  if(!s.setUser(user,name,uid)){ui.say("GECERSIZ KULLANICI",now);return false;}
  snprintf(m,24,"IST%u: %.16s",s.id,(name&&name[0])?name:user);ui.say(m,now);
  if(fromCard){bz.play(SND_CARD,s.id,1,now);s.loginAt=now;}
  ui.loggedIn(idx);
  char b[220];
  snprintf(b,sizeof b,"{\"type\":\"event\",\"station_id\":%u,\"event\":\"user\",\"user_id\":\"%s\",\"rfid_uid\":\"%s\",\"session_id\":\"%s\"}",s.id,s.user,s.uid,s.session);
  emitJson(b,true);
  ui.syncMode(now);
  return true;
}
static void onCard(const char* uid,uint32_t now){
  // 1) Bu kart zaten girisli: o kullanicinin cikisi. Set suruyorsa veri kaybolmasin diye onay sorulur.
  for(uint8_t j=0;j<NST;j++){
    if(!st[j].hasUser()||strcmp(st[j].uid,uid)!=0)continue;
    if(now-st[j].loginAt<LOGOUT_GUARD_MS)return;
    if(st[j].running()){ui.askLogout(j);ui.say("SET SURUYOR: ONAY?",now,1500);bz.play(SND_CARD,st[j].id,1,now);}
    else{ui.focus(j);logoutStation(j,now);}
    return;
  }
  // 2) Yeni kart: bos istasyona atanir. Diger istasyondaki antrenman devam eder.
  int8_t i=-1;
  for(uint8_t j=0;j<NST;j++) if(!st[j].hasUser()&&!pendingCard[j][0]){i=j;break;}
  if(i<0){ui.say(NST>1?"2 KULLANICI AKTIF":"ISTASYON DOLU",now);bz.play(SND_ERROR,0,1,now);return;}
  Station& s=st[i];
  char b[120];snprintf(b,sizeof b,"{\"type\":\"rfid\",\"station_id\":%u,\"uid\":\"%s\"}",s.id,uid);emitJson(b,true);
  for(const KnownCard& k:KNOWN_CARDS) if(strcmp(k.uid,uid)==0){assignUser(i,k.user,k.name,uid,true);return;}
  strcpy(pendingCard[i],uid);pendingAt[i]=now;ui.say("KART SORULUYOR (PC)",now,2500);
}

// PROG <ist> <kullanici> <program_id> <egzersiz>:<set>:<hedef>:<dinlenme> ...  (antrenorun onayladigi program)
// Yalnizca o kullanici o istasyondaysa uygulanir. Calisan setin hedefi degismez. Canli mesajdaki "prog" alani
// PC'ye hangi programin cihazda oldugunu bildirir; PC ayni programi o zamana kadar tekrar gonderir.
static bool progCommand(const char* line,uint32_t now){
  if(strncmp(line,"PROG ",5))return false;
  int n=0,off=0; char u[33]; unsigned long pid=0;
  if(sscanf(line+5,"%d %32s %lu%n",&n,u,&pid,&off)<3||n<1||n>NST||!pid){emitJson("{\"type\":\"error\",\"msg\":\"bad PROG\"}",false);return true;}
  Station& s=st[n-1];
  if(strcmp(s.user,u)!=0){ack(n,"PROG",false,"user not at station");return true;}
  ExPlan np[EX_COUNT]; bool have[EX_COUNT]={false,false,false,false}; int cnt=0;
  const char* p=line+5+off;
  while(*p){
    while(*p==' ')++p;
    if(!*p)break;
    char ek[12]; int sets=0,used=0; float t=0,r=0;
    if(sscanf(p,"%11[a-z]:%d:%f:%f%n",ek,&sets,&t,&r,&used)!=4||used<=0){ack(n,"PROG",false,"bad item");return true;}
    int e=exFromKey(ek);
    if(e<0||sets<1||sets>8||!(t>=1&&t<=(exIsReps(e)?100:600))||!(r>=0&&r<=600)){ack(n,"PROG",false,"bad values");return true;}
    np[e]={(uint8_t)sets,t,r}; have[e]=true; ++cnt; p+=used;
  }
  if(!cnt){ack(n,"PROG",false,"empty");return true;}
  for(uint8_t e=0;e<EX_COUNT;e++) if(have[e]) s.applyPlan(e,np[e].sets,np[e].target,np[e].rest);
  bool fresh=s.progId!=pid; s.progId=pid;
  if(fresh){char m[24];snprintf(m,24,"IST%d: YENI PROGRAM",n);ui.say(m,now,1500);bz.play(SND_CARD,s.id,1,now);}
  ack(n,"PROG",true,"");
  s.sendLive(now);                      // PC program kimligini hemen gorsun
  return true;
}

// ---- komutlar ----
static void help(){
  Serial.println("{\"type\":\"info\",\"msg\":\"Komutlar: S1|S2 USER U01 [isim] | S1 LOGOUT | S1 EX pushup|squat|plank|hang | S1 TARGET 10 | S1 REST 60 | S1 CAL a b | S1 START | S1 STOP | S1 CANCEL | S1 SESSION NEW|id | SEL 1|2 | STATUS | CARD n uid user [isim] | CARDUNKNOWN n uid | PROG n user id ex:set:hedef:dinlenme ... Onek yoksa secili istasyon.\"}");
}
static void command(char* line){
  while(*line==' ')++line;
  size_t L=strlen(line); while(L&&(line[L-1]=='\r'||line[L-1]==' '))line[--L]=0;
  if(!L)return;
  uint32_t now=millis();
  if(!strcmp(line,"HELP")){help();return;}
  if(!strcmp(line,"STATUS")){for(uint8_t i=0;i<NST;i++)st[i].sendLive(now);return;}
  if(progCommand(line,now))return;   // PROG: antrenorun onayladigi program
  if(planCommand(line))return;       // OFFER / APPLY / OFFERCANCEL (onceki sporcu onayli akis)
  int n; char a[40],b2[40],rest[64];
  if(sscanf(line,"SEL %d",&n)==1){if(n>=1&&n<=NST){ui.sel=n-1;ack(n,"SEL",true,"");}else ack(n,"SEL",false,"no such station");return;}
  if(!strncmp(line,"CARDUNKNOWN ",12)){
    if(sscanf(line+12,"%d %20s",&n,a)==2&&n>=1&&n<=NST){
      char m[24];snprintf(m,24,"IST%d: KART KAYITSIZ",n);ui.say(m,now);bz.play(SND_ERROR,0,1,now);pendingCard[n-1][0]=0;
    }
    return;
  }
  if(!strncmp(line,"CARD ",5)){
    rest[0]=0;
    int k=sscanf(line+5,"%d %20s %32s %63[^\n]",&n,a,b2,rest);
    if(k>=3&&n>=1&&n<=NST){
      // PC (SQLite) karti tanidi. Kart hala bu istasyonda bekliyorsa ya da ayni kart atanmissa uygula.
      if(!strcmp(pendingCard[n-1],a)||!strcmp(st[n-1].uid,a)){pendingCard[n-1][0]=0;ack(n,"CARD",assignUser(n-1,b2,rest,a,true),b2);}
      else ack(n,"CARD",false,"card no longer pending");
    }
    return;
  }
  // Istasyon oneki: "S1 ..." / "S2 ..."; yoksa secili istasyon (eski tek istasyon komutlariyla uyum).
  uint8_t i=ui.sel; char* c=line;
  if((line[0]=='S'||line[0]=='s')&&(line[1]=='1'||line[1]=='2')&&line[2]==' '){i=line[1]-'1';c=line+3;}
  if(i>=NST){ack(i+1,"?",false,"station 2 disabled (ENABLE_STATION2=0)");return;}
  Station& s=st[i]; int id=s.id;
  if(!strcmp(c,"START")){startStation(i,now);ack(id,"START",s.running(),"");return;}
  if(!strcmp(c,"STOP")){bool was=s.running();stopStation(i,now);ack(id,"STOP",was,"");return;}
  if(!strcmp(c,"CANCEL")){bool was=s.running();cancelStation(i,now);ack(id,"CANCEL",was,"");return;}
  if(!strcmp(c,"LOGOUT")){bool ok=!s.running();logoutStation(i,now);ack(id,"LOGOUT",ok,"");return;}
  if(s.running()&&strncmp(c,"TARGET ",7)){ack(id,c,false,"stop the set first");return;}
  rest[0]=0;
  if(sscanf(c,"USER %32s %63[^\n]",a,rest)>=1){ack(id,"USER",assignUser(i,a,rest,"",false),a);return;}
  if(sscanf(c,"EX %20s",a)==1){int e=exFromKey(a);ack(id,"EX",s.setExercise(e),a);return;}
  float f,g;
  if(sscanf(c,"TARGET %f",&f)==1){bool ok=f>0&&f<=600&&!s.running();if(ok){s.target[s.ex]=f;s.plan[s.ex].target=f;}ack(id,"TARGET",ok,"");return;}
  if(sscanf(c,"REST %f",&f)==1){bool ok=f>=0&&f<=600;if(ok){s.restPlan=f;s.plan[s.ex].rest=f;}ack(id,"REST",ok,"");return;}
  if(sscanf(c,"CAL %f %f",&f,&g)==2){Calib k{f,g};bool ok=calibValid(s.ex,k);if(ok)s.cal[s.ex]=k;ack(id,"CAL",ok,ok?"":"invalid calibration");return;}
  if(sscanf(c,"SESSION %32s",a)==1){
    bool ok=s.hasUser(); if(ok){ if(!strcmp(a,"NEW"))s.newSession(); else if(safeId(a)){strcpy(s.session,a);s.setIndex=1;s.hasStop=false;} else ok=false; }
    ack(id,"SESSION",ok,s.session);return;
  }
  help();
}
static char serBuf[200]; static uint8_t serN=0;
static void readSerial(){   // bloklamayan satir okuma (readStringUntil bekletir)
  while(Serial.available()){
    int ch=Serial.read(); if(ch<0)break;
    if(ch=='\n'){serBuf[serN]=0;command(serBuf);serN=0;}
    else if(serN<sizeof(serBuf)-1)serBuf[serN++]=(char)ch;
  }
}

// ---- istasyon basina geri bildirim zamanlayicilari ----
static void stationTimers(Station& s,uint32_t now){
  if(s.running()&&!exIsReps(s.ex)&&s.motion.holding){
    uint32_t hold=s.motion.currentHoldMs(now), tgt=(uint32_t)(s.setTarget*1000);
    if(!s.targetDone&&hold>=tgt){s.targetDone=true;bz.play(SND_TARGET,s.id,2,now);}
    else if(!s.targetDone){int left=(tgt-hold+999)/1000; if(left<=3&&left!=s.lastHoldTick){s.lastHoldTick=left;bz.play(SND_TICK,s.id,1,now);}}
  }
  if(s.state==ST_REST){
    int left=(int)s.restPlan-(int)s.restSeconds(now);
    if(left!=s.lastRestTick){
      if(left==10)bz.play(SND_REST_10,s.id,1,now);
      else if(left==0)bz.play(SND_REST_END,s.id,2,now);
      s.lastRestTick=left;
    }
  }
  if(now-s.lastLive>=LIVE_EVERY_MS)s.sendLive(now);
}

void setup(){
#if defined(ARDUINO_ARCH_ESP32)
  Serial.setTxBufferSize(4096);   // seri yazma bloklamasin (canli JSON akisi)
  uint32_t r=esp_random(); snprintf(g_bootId,sizeof g_bootId,"%04X",(unsigned)(r&0xFFFF));
#else
  snprintf(g_bootId,sizeof g_bootId,"%04X",(unsigned)(rand()&0xFFFF));
#endif
  Serial.begin(115200);
  for(uint8_t i=0;i<2;i++)st[i].init(i+1);
  st[1].ex=EX_SQUAT;   // varsayilan: iki istasyon farkli egzersiz (menuden degisir)
  pinMode(PIN_JOY_SW,INPUT_PULLUP);
  bz.begin(); ui.begin(); ui.syncMode(millis()); rfidSetup(); us.begin(); netBegin();
  char b[160];
  snprintf(b,sizeof b,"{\"type\":\"hello\",\"fw\":\"%s\",\"boot\":\"%s\",\"stations\":%u,\"wifi\":%s,\"slot_ms\":%d}",FW_VERSION,g_bootId,NST,ENABLE_WIFI?"true":"false",SENSOR_SLOT_MS);
  emitJson(b,true);
  help();
}

void loop(){
  uint32_t now=millis();
  readSerial();
  char cmd[160]; while(netPollCommand(cmd,sizeof cmd))command(cmd);
  planLoop(now);

  // 1) Olcum: sirali tetikleme, sonuc sahibine gider. Menu/ekran bunu durdurmaz.
  uint8_t ch; float cm; uint32_t at;
  if(us.poll(now,ch,cm,at)&&ch<NST){
    Station& s=st[ch]; bool wasHold=s.motion.holding;
    int r=s.onSample(cm,at);
    if(s.running()){
      // her gecerli tam tekrarda kisa bip; hedefe ulasinca bir kez hedef sesi (set BITMEZ, sporcu devam edebilir)
      if(r==1){ if(!s.targetDone&&s.motion.full>=(unsigned)s.setTarget){s.targetDone=true;bz.play(SND_TARGET,s.id,2,now);} else bz.play(SND_REP,s.id,1,now); }
      else if(r==2) bz.play(SND_HALF,s.id,1,now);
      if(!exIsReps(s.ex)&&s.motion.holding!=wasHold){bz.play(s.motion.holding?SND_HOLD_ON:SND_HOLD_OFF,s.id,1,now);s.lastHoldTick=-1;}
    }
  }
  // 2) Istasyon zamanlayicilari ve canli mesajlar
  for(uint8_t i=0;i<NST;i++){
    stationTimers(st[i],now);
    if(pendingCard[i][0]&&now-pendingAt[i]>2500){pendingCard[i][0]=0;ui.say("BILINMEYEN KART",now);bz.play(SND_ERROR,0,1,now);}
  }
  // 3) Joystick (ortak)
#if ENABLE_JOYSTICK
  ui.onJoy(joy.update(analogRead(PIN_JOY_X),analogRead(PIN_JOY_Y),digitalRead(PIN_JOY_SW)==LOW,now),now);
#endif
  // 4) RFID (ortak): yeni kart bos istasyona atanir, girisli kart cikis yapar
  char uid[21]; if(rfidPoll(uid,now))onCard(uid,now);
  // 5) Ekran ve ses
  ui.update(now);
  bz.update(now);
}
