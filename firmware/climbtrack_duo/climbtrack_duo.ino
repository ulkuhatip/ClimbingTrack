// ClimbTrack Duo - AI-Powered Motion Analysis and Remote Training System
// Tek ESP32 (Deneyap Kart / 1A v1, ESP32-WROVER-E), iki HC-SR04 = iki bagimsiz antrenman istasyonu.
// Ortak: RFID (RC522), OLED (SSD1306, Adafruit), joystick, buzzer. Pinler: config.h ve PIN_TABLOSU.md.
// Arkadasin calisan sinav kodu (firmware/arkadas_orijinal) temel alindi; delay() ve pulseIn() kaldirildi,
// her sey millis() tabanli durum makineleriyle calisir.
//
// Cikti: USB seri (115200) uzerinden satir basina bir JSON mesaji:
//   hello | live (anlik olcum, istasyon basina 5 Hz) | set (tamamlanan set) | event | rfid | ack | ui | info
// Girdi: satir komutlari, ornek "S1 EX squat", "S2 START", "CARD 1 62685B51 U01 User 1". HELP ile liste.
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

#define FW_VERSION "climbtrack-duo 1.0"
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
  if(!s.start(now)){ui.say(s.hasUser()?"Already running":"Scan card first",now);bz.play(SND_ERROR,0,1,now);return;}
  char m[24];snprintf(m,24,"IST%u START",s.id);ui.say(m,now,900);
  bz.play(SND_START,s.id,2,now);
  ui.syncMode(now);
}
void stopStation(uint8_t i,uint32_t now){
  Station& s=st[i]; bool valid; float act;
  if(!s.stop(now,valid,act))return;
  char m[24];snprintf(m,24,valid?"IST%u done %.0f":"IST%u INVALID",s.id,act);ui.say(m,now);
  bz.play(valid?SND_STOP:SND_INVALID,s.id,3,now);
  ui.syncMode(now);
}
void cancelStation(uint8_t i,uint32_t now){
  Station& s=st[i];
  if(!s.cancel(now))return;
  ui.say("Cancelled",now);
  bz.play(SND_INVALID,s.id,2,now);
  ui.syncMode(now);
}
void startRace(uint32_t now){
  if(NST<2||!st[0].hasUser()||!st[1].hasUser()||st[0].running()||st[1].running()){
    ui.say("Need 2 idle users",now);bz.play(SND_ERROR,0,1,now);return;
  }
  st[1].setExercise(st[0].ex);
  st[1].target[st[1].ex]=st[0].target[st[0].ex];
  st[0].start(now);
  st[1].start(now);
  ui.say("VS START!",now,900);
  bz.play(SND_START,0,2,now);
  ui.syncMode(now);
}
void finishRace(uint32_t now){
  bool v0=false,v1=false; float a0=0,a1=0;
  float d0=st[0].running()?(now-st[0].setStart)/1000.0f:0;
  float d1=st[1].running()?(now-st[1].setStart)/1000.0f:0;
  if(st[0].running()) st[0].stop(now,v0,a0);
  if(st[1].running()) st[1].stop(now,v1,a1);
  ui.setRaceResult(st[0].ex,dispName(st[0]),a0,d0,dispName(st[1]),a1,d1,st[0].target[st[0].ex]);
  bz.play(SND_STOP,0,3,now);
  ui.syncMode(now);
}
void cancelRace(uint32_t now){
  bool any=false;
  if(st[0].running()){st[0].cancel(now);any=true;}
  if(st[1].running()){st[1].cancel(now);any=true;}
  if(any){ui.say("Race cancelled",now);bz.play(SND_INVALID,0,2,now);}
  ui.syncMode(now);
}
// Ayni kullanici ayni anda iki istasyonda olamaz (kayitlar karismasin).
bool assignUser(uint8_t idx,const char* user,const char* name,const char* uid,bool fromCard){
  uint32_t now=millis(); Station& s=st[idx]; char m[24];
  if(s.running()){ui.say("Set running",now);bz.play(SND_ERROR,0,1,now);return false;}
  for(uint8_t j=0;j<NST;j++){
    if(j==idx||strcmp(st[j].user,user)!=0)continue;
    if(st[j].running()){snprintf(m,24,"%s busy IST%u",user,st[j].id);ui.say(m,now);bz.play(SND_ERROR,0,1,now);
      char b[160];snprintf(b,sizeof b,"{\"type\":\"error\",\"station_id\":%u,\"msg\":\"user %s busy on station %u\"}",s.id,user,st[j].id);emitJson(b,true);return false;}
    st[j].logout();   // bosta ise diger istasyondan alinir
  }
  if(!s.setUser(user,name,uid)){ui.say("Invalid user",now);return false;}
  snprintf(m,24,"IST%u: %s",s.id,(name&&name[0])?name:user);ui.say(m,now);
  if(fromCard)bz.play(SND_CARD,s.id,1,now);
  char b[220];
  snprintf(b,sizeof b,"{\"type\":\"event\",\"station_id\":%u,\"event\":\"user\",\"user_id\":\"%s\",\"rfid_uid\":\"%s\",\"session_id\":\"%s\"}",s.id,s.user,s.uid,s.session);
  emitJson(b,true);
  ui.syncMode(now);
  return true;
}
static void onCard(const char* uid,uint32_t now){
  for(uint8_t j=0;j<NST;j++){
    if(st[j].running()){ui.say("Workout active",now);bz.play(SND_ERROR,0,1,now);return;}
  }
  for(uint8_t j=0;j<NST;j++){
    if(st[j].hasUser()&&strcmp(st[j].uid,uid)==0){ui.say("Already logged in",now);bz.play(SND_ERROR,0,1,now);return;}
  }
  uint8_t i=0;
  if(!st[0].hasUser()) i=0;
  else if(NST>1&&!st[1].hasUser()) i=1;
  else if(NST>1){ui.say("2 users active",now);bz.play(SND_ERROR,0,1,now);return;}
  else i=0;
  Station& s=st[i];
  char b[120];snprintf(b,sizeof b,"{\"type\":\"rfid\",\"station_id\":%u,\"uid\":\"%s\"}",s.id,uid);emitJson(b,true);
  for(const KnownCard& k:KNOWN_CARDS) if(strcmp(k.uid,uid)==0){assignUser(i,k.user,k.name,uid,true);return;}
  strcpy(pendingCard[i],uid);pendingAt[i]=now;ui.say("Checking card (PC)",now,2500);
}

// ---- komutlar ----
static void help(){
  Serial.println("{\"type\":\"info\",\"msg\":\"Komutlar: S1|S2 USER U01 [isim] | S1 LOGOUT | S1 EX pushup|squat|plank|hang | S1 TARGET 10 | S1 REST 60 | S1 CAL a b | S1 START | S1 STOP | S1 CANCEL | S1 SESSION NEW|id | SEL 1|2 | STATUS | CARD n uid user [isim] | CARDUNKNOWN n uid. Onek yoksa secili istasyon.\"}");
}
static void command(char* line){
  while(*line==' ')++line;
  size_t L=strlen(line); while(L&&(line[L-1]=='\r'||line[L-1]==' '))line[--L]=0;
  if(!L)return;
  uint32_t now=millis();
  if(!strcmp(line,"HELP")){help();return;}
  if(!strcmp(line,"STATUS")){for(uint8_t i=0;i<NST;i++)st[i].sendLive(now);return;}
  if(planCommand(line))return;   // OFFER / APPLY / OFFERCANCEL
  int n; char a[40],b2[40],rest[64];
  if(sscanf(line,"SEL %d",&n)==1){if(n>=1&&n<=NST){ui.sel=n-1;ack(n,"SEL",true,"");}else ack(n,"SEL",false,"no such station");return;}
  if(!strncmp(line,"CARDUNKNOWN ",12)){
    if(sscanf(line+12,"%d %20s",&n,a)==2&&n>=1&&n<=NST){
      char m[24];snprintf(m,24,"IST%d kart kayitsiz",n);ui.say(m,now);bz.play(SND_ERROR,0,1,now);pendingCard[n-1][0]=0;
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
  if(!strcmp(c,"LOGOUT")){bool ok=!s.running();s.logout();ui.syncMode(now);ack(id,"LOGOUT",ok,"");return;}
  if(s.running()&&strncmp(c,"TARGET ",7)){ack(id,c,false,"stop the set first");return;}
  rest[0]=0;
  if(sscanf(c,"USER %32s %63[^\n]",a,rest)>=1){ack(id,"USER",assignUser(i,a,rest,"",false),a);return;}
  if(sscanf(c,"EX %20s",a)==1){int e=exFromKey(a);ack(id,"EX",s.setExercise(e),a);return;}
  float f,g;
  if(sscanf(c,"TARGET %f",&f)==1){bool ok=f>0&&f<=600&&!s.running();if(ok)s.target[s.ex]=f;ack(id,"TARGET",ok,"");return;}
  if(sscanf(c,"REST %f",&f)==1){bool ok=f>=0&&f<=600;if(ok)s.restPlan=f;ack(id,"REST",ok,"");return;}
  if(sscanf(c,"CAL %f %f",&f,&g)==2){Calib k{f,g};bool ok=calibValid(s.ex,k);if(ok)s.cal[s.ex]=k;ack(id,"CAL",ok,ok?"":"invalid calibration");return;}
  if(sscanf(c,"SESSION %32s",a)==1){
    bool ok=s.hasUser(); if(ok){ if(!strcmp(a,"NEW"))s.newSession(); else if(safeId(a)){strcpy(s.session,a);s.setIndex=1;s.hasStop=false;} else ok=false; }
    ack(id,"SESSION",ok,s.session);return;
  }
  help();
}
static char serBuf[128]; static uint8_t serN=0;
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
    uint32_t hold=s.motion.currentHoldMs(now), tgt=(uint32_t)(s.target[s.ex]*1000);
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
  char cmd[96]; while(netPollCommand(cmd,sizeof cmd))command(cmd);
  planLoop(now);

  // 1) Olcum: sirali tetikleme, sonuc sahibine gider. Menu/ekran bunu durdurmaz.
  uint8_t ch; float cm; uint32_t at;
  if(us.poll(now,ch,cm,at)&&ch<NST){
    Station& s=st[ch]; bool wasHold=s.motion.holding;
    int r=s.onSample(cm,at);
    if(s.running()){
      if(r==1){ if(!s.targetDone&&s.motion.full>=(unsigned)s.target[s.ex]){s.targetDone=true;bz.play(SND_TARGET,s.id,2,now);} else bz.play(SND_REP,s.id,1,now); }
      else if(r==2) bz.play(SND_HALF,s.id,1,now);
      if(!exIsReps(s.ex)&&s.motion.holding!=wasHold){bz.play(s.motion.holding?SND_HOLD_ON:SND_HOLD_OFF,s.id,1,now);s.lastHoldTick=-1;}
    }
  }
  // 2) Istasyon zamanlayicilari ve canli mesajlar
  for(uint8_t i=0;i<NST;i++){
    stationTimers(st[i],now);
    if(pendingCard[i][0]&&now-pendingAt[i]>2500){pendingCard[i][0]=0;ui.say("Bilinmeyen kart",now);bz.play(SND_ERROR,0,1,now);}
  }
  // 3) Joystick (ortak)
#if ENABLE_JOYSTICK
  ui.onJoy(joy.update(analogRead(PIN_JOY_X),analogRead(PIN_JOY_Y),digitalRead(PIN_JOY_SW)==LOW,now),now);
#endif
  // 4) RFID (ortak, secili istasyona atanir)
  char uid[21]; if(rfidPoll(uid,now))onCard(uid,now);
  // 5) Ekran ve ses
  ui.update(now);
  bz.update(now);
}
