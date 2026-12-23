#pragma once
// Bir antrenman istasyonu = bir HC-SR04 + o anki sporcu + kendi durum makinesi ve zamanlayicilari.
// Iki istasyon birbirinden tamamen bagimsizdir: ayri kullanici, egzersiz, seans, set sayaci, dinlenme saati.
#include <Arduino.h>
#include <stdio.h>
#include <string.h>
#include <ctype.h>
#include "motion.h"

// climbtrack_duo.ino tanimlar: JSON satirini USB'ye yazar ve (Wi-Fi aciksa) gonderim kuyruguna koyar.
void emitJson(const char* json,bool important);
extern char g_bootId[5];

enum StState : uint8_t { ST_IDLE, ST_RUN, ST_REST };
inline const char* stStateKey(uint8_t s){return s==ST_RUN?"RUN":s==ST_REST?"REST":"IDLE";}

inline bool safeId(const char* s){
  size_t n=strlen(s); if(n<1||n>32)return false;
  for(size_t i=0;i<n;i++)if(!isalnum((unsigned char)s[i])&&s[i]!='-'&&s[i]!='_')return false;
  return true;
}
inline bool safeName(const char* s){
  size_t n=strlen(s); if(n<1||n>20)return false;
  for(size_t i=0;i<n;i++)if(!isalnum((unsigned char)s[i])&&s[i]!=' '&&s[i]!='-'&&s[i]!='_'&&s[i]!='.')return false;
  return true;
}
// JSON icin sayi: NaN/gecersiz -> null
inline void jnum(char* b,size_t n,float v,int dec){ if(v!=v||v<-1e6||v>1e6)snprintf(b,n,"null"); else snprintf(b,n,"%.*f",dec,v); }

// Antrenor tarafindan onaylanan program (PC'den PROG komutuyla gelir). Program yoksa varsayilan hedefler kullanilir.
struct ExPlan { uint8_t sets; float target; float rest; };   // target: sinav/squat tekrar, plank/hang saniye
static const ExPlan DEFAULT_PLAN[EX_COUNT]={{3,10,60},{3,12,60},{3,30,60},{3,10,90}};

struct LastResult {
  bool has=false;
  uint8_t ex=EX_PUSHUP;
  float actual=0, target=0, durS=0;
  uint16_t half=0;
  bool valid=false;
};

struct Station {
  uint8_t id=1;
  char user[33]="", name[21]="", uid[21]="", session[33]="";
  uint8_t ex=EX_PUSHUP; StState state=ST_IDLE;
  float target[EX_COUNT]={10,12,30,10};   // sinav/squat: tekrar, plank/hang: saniye
  float restPlan=60;
  Calib cal[EX_COUNT];
  uint16_t setIndex=1, sessionNo=0;
  Motion motion;
  LastResult lastRes;
  // zaman
  uint32_t setStart=0, stopAt=0; bool hasStop=false;   // gercek dinlenme: onceki STOP -> bu START
  float lastRestS=0; bool lastRestMeasured=false;
  // sensor
  float dist=-1; uint32_t lastSampleMs=0, lastValidMs=0;
  // canli mesaj tamponu (araya giren olcumler)
  uint32_t sMs[8]; float sCm[8]; uint8_t sN=0; uint32_t lastLive=0, seq=0;
  bool targetDone=false; int lastRestTick=-1; int lastHoldTick=-1;
  // program ve egzersiz basina tamamlanan set sayisi (bu oturumda)
  ExPlan plan[EX_COUNT]; uint8_t done[EX_COUNT]={0,0,0,0}; uint32_t progId=0;
  float setTarget=0;          // calisan setin hedefi (set basinda sabitlenir: set surerken gelen program onu degistirmez)
  uint32_t loginAt=0;         // ayni kartin hemen tekrar okunmasini cikis saymamak icin

  void init(uint8_t i){id=i;for(int e=0;e<EX_COUNT;e++)cal[e]=defaultCalib(e);resetPlan();}
  void resetPlan(){
    for(int e=0;e<EX_COUNT;e++){plan[e]=DEFAULT_PLAN[e];target[e]=plan[e].target;done[e]=0;}
    progId=0; restPlan=plan[ex].rest;
  }
  // PROG ile gelen bir egzersizin programi. Calisan set etkilenmez (setTarget).
  void applyPlan(uint8_t e,uint8_t sets,float tgt,float rest){
    if(e>=EX_COUNT)return;
    plan[e]={sets,tgt,rest}; target[e]=tgt;
    if(e==ex&&!running())restPlan=rest;
  }
  // Panel icin set numarasi: set suruyorsa calisan set, degilse tamamlanan set sayisi.
  uint8_t setNo()const{return running()?done[ex]+1:done[ex];}
  bool exDone(uint8_t e)const{return e<EX_COUNT&&done[e]>=plan[e].sets;}
  bool running()const{return state==ST_RUN;}
  bool hasUser()const{return user[0]!=0;}
  float restSeconds(uint32_t now)const{return hasStop?(now-stopAt)/1000.0f:-1;}
  bool sensorOk(uint32_t now)const{return lastValidMs&&now-lastValidMs<=1000;}

  void newSession(){
    ++sessionNo; snprintf(session,sizeof session,"S%u-%s-%02u",id,g_bootId,sessionNo);
    setIndex=1; hasStop=false; if(state==ST_REST)state=ST_IDLE;
  }
  // Kullanici degisirse yeni seans: onceki kullanicinin dinlenme saati ve set sayaci devralinmaz.
  bool setUser(const char* u,const char* nm,const char* card){
    if(running()||!safeId(u))return false;
    bool changed=strcmp(u,user)!=0;
    strncpy(user,u,32);user[32]=0;
    strncpy(name,(nm&&safeName(nm))?nm:"",20);name[20]=0;
    strncpy(uid,card?card:"",20);uid[20]=0;
    if(changed||!session[0]){newSession();resetPlan();}
    return true;
  }
  // Cikis: oturum kapanir. PC bu olayla seansi kapatir ve antrenor icin yeni AI program onerisi hazirlar.
  bool logout(){
    if(running())return false;
    if(user[0]){
      char b[200];
      snprintf(b,sizeof b,"{\"type\":\"event\",\"station_id\":%u,\"event\":\"logout\",\"user_id\":\"%s\",\"session_id\":\"%s\",\"sets\":%u}",
        id,user,session,(unsigned)(setIndex-1));
      emitJson(b,true);
    }
    user[0]=name[0]=uid[0]=0; session[0]=0; hasStop=false; state=ST_IDLE; lastRes=LastResult(); resetPlan();
    return true;
  }
  bool setExercise(int e){ if(running()||e<0||e>=EX_COUNT)return false; if(e!=ex){ex=e;} restPlan=plan[ex].rest; return true; }

  bool start(uint32_t now){
    if(running()||!hasUser())return false;
    sendLive(now);                      // set oncesi olcumler IDLE/REST olarak gider
    float r=restSeconds(now);
    lastRestMeasured=r>=0; lastRestS=lastRestMeasured?r:restPlan;
    motion.begin(ex,cal[ex],now);
    setTarget=target[ex];
    setStart=now; state=ST_RUN; targetDone=false; lastHoldTick=-1;
    char b[260];
    snprintf(b,sizeof b,"{\"type\":\"event\",\"station_id\":%u,\"event\":\"start\",\"user_id\":\"%s\",\"session_id\":\"%s\",\"set_index\":%u,\"exercise\":\"%s\",\"target\":%.1f,\"rest_before_s\":%.1f,\"rest_measured\":%s}",
      id,user,session,setIndex,exKey(ex),setTarget,lastRestS,lastRestMeasured?"true":"false");
    emitJson(b,true);
    return true;
  }
  float actual(uint32_t now)const{ return exIsReps(ex)?(float)motion.full:motion.longestHoldMs(now)/1000.0f; }

  // STOP: set kaydini (tamamlanan set) olusturur. valid=false ise PC kaydetmez.
  bool stop(uint32_t now,bool& valid,float& act){
    if(!running())return false;
    sendLive(now);                      // son olcumler hala bu setin (RUN) parcasi olarak gider: replay eksiksiz
    SetMetrics m=motion.finish(now);
    act=exIsReps(ex)?(float)m.full:m.holdLongestS;
    // Gecerlilik: olcumlerin en az %70'i gecerli; tekrar modunda baslangic konumu en az bir kez dogrulandi.
    valid=motion.anyValid && m.invalidRatio<=0.30f && (!exIsReps(ex)||motion.armed);
    lastRes={true,ex,act,setTarget,m.setDurS,m.half,valid};
    static char b[1800]; char n1[16],n2[16],n3[16],n4[16],n5[16],n6[16],n7[16],n8[16],n9[16];
    jnum(n1,16,m.repMeanS,2);jnum(n2,16,m.repStdS,2);jnum(n3,16,m.romMeanCm,1);jnum(n4,16,m.romStdCm,1);
    jnum(n5,16,m.tempoRpm,1);jnum(n6,16,m.consistency>=0?m.consistency:NAN,1);jnum(n7,16,m.holdStabCm>=0?m.holdStabCm:NAN,1);
    jnum(n8,16,m.downMeanS,2);jnum(n9,16,m.upMeanS,2);
    int k=snprintf(b,sizeof b,
      "{\"type\":\"set\",\"station_id\":%u,\"user_id\":\"%s\",\"rfid_uid\":\"%s\",\"session_id\":\"%s\",\"set_index\":%u,"
      "\"exercise\":\"%s\",\"target\":%.2f,\"actual\":%.2f,\"rest_before_s\":%.2f,\"rest_measured\":%s,\"valid\":%s,"
      "\"device_start_ms\":%lu,\"device_end_ms\":%lu,\"boot\":\"%s\",\"cal\":[%.1f,%.1f],"
      "\"metrics\":{\"full_reps\":%u,\"half_reps\":%u,\"rejected_reps\":%u,\"rep_time_mean_s\":%s,\"rep_time_std_s\":%s,"
      "\"down_time_mean_s\":%s,\"up_time_mean_s\":%s,\"rom_mean_cm\":%s,\"rom_std_cm\":%s,\"tempo_rpm\":%s,\"consistency\":%s,"
      "\"set_duration_s\":%.2f,\"hold_total_s\":%.2f,\"hold_longest_s\":%.2f,\"hold_breaks\":%u,\"hold_stability_cm\":%s,"
      "\"invalid_ratio\":%.3f,\"max_gap_ms\":%lu,\"gaps\":%u,\"spikes\":%u},\"reps\":[",
      id,user,uid,session,setIndex,exKey(ex),setTarget,act,lastRestS,lastRestMeasured?"true":"false",valid?"true":"false",
      (unsigned long)setStart,(unsigned long)now,g_bootId,cal[ex].a,cal[ex].b,
      m.full,m.half,m.rejected,n1,n2,n8,n9,n3,n4,n5,n6,m.setDurS,m.holdTotalS,m.holdLongestS,m.breaks,n7,
      m.invalidRatio,(unsigned long)m.maxGapMs,m.gaps,m.spikes);
    for(uint8_t i=0;i<motion.nReps&&k<(int)sizeof(b)-40;i++){
      const RepInfo& r=motion.reps[i];
      k+=snprintf(b+k,sizeof(b)-k,"%s[%u,%u,%.1f,%d]",i?",":"",r.durMs,r.downMs,r.romMm/10.0f,r.full?1:0);
    }
    snprintf(b+k,sizeof(b)-k,"]}");
    emitJson(b,true);
    state=ST_REST; stopAt=now; hasStop=true; lastRestTick=-1;
    ++setIndex;
    if(valid&&done[ex]<255)++done[ex];   // gecersiz olcumlu set sayilmaz: sporcu seti tekrarlayabilir
    restPlan=plan[ex].rest;
    return true;
  }

  // CANCEL: aktif seti iptal eder. Set JSON'u gondermez, setIndex artirmaz, dinlenme baslatmaz.
  bool cancel(uint32_t now){
    if(!running())return false;
    char b[220];
    snprintf(b,sizeof b,"{\"type\":\"event\",\"station_id\":%u,\"event\":\"cancel\",\"user_id\":\"%s\",\"session_id\":\"%s\",\"set_index\":%u}",
      id,user,session,setIndex);
    emitJson(b,false);
    MotionCfg k=motion.cfg; motion=Motion(); motion.cfg=k;
    state=ST_IDLE; targetDone=false; lastHoldTick=-1;
    sendLive(now);
    return true;
  }

  // Sensor olcumu geldi. Donus: motion.update sonucu (1 tam tekrar, 2 yarim tekrar).
  int onSample(float cm,uint32_t at){
    dist=cm; lastSampleMs=at; if(cm>=2&&cm<=400)lastValidMs=at;
    if(sN<8){sMs[sN]=at;sCm[sN]=cm;++sN;}
    return running()?motion.update(cm,at):0;
  }
  // Canli durum mesaji (anlik olcum). Set kayitlarindan AYRI bir mesaj turudur.
  void sendLive(uint32_t now){
    lastLive=now;
    static char b[1024]; char d[12],rt[12],el[12],hold[12];
    bool ok=sensorOk(now);
    jnum(d,12,ok&&dist>=2?dist:NAN,1);
    float r=restSeconds(now); jnum(rt,12,(!running()&&r>=0)?r:NAN,1);
    jnum(el,12,running()?(now-setStart)/1000.0f:NAN,1);
    jnum(hold,12,running()&&!exIsReps(ex)?motion.currentHoldMs(now)/1000.0f:NAN,1);
    int k=snprintf(b,sizeof b,
      "{\"type\":\"live\",\"station_id\":%u,\"seq\":%lu,\"ms\":%lu,\"boot\":\"%s\",\"user_id\":%s%s%s,\"rfid_uid\":\"%s\",\"name\":\"%s\","
      "\"exercise\":\"%s\",\"session_id\":\"%s\",\"set_index\":%u,\"state\":\"%s\",\"armed\":%s,\"repetition_count\":%u,\"half_reps\":%u,"
      "\"target\":%.1f,\"elapsed_time\":%s,\"rest_time\":%s,\"rest_plan\":%.0f,\"hold_time\":%s,\"hold_longest\":%.1f,\"in_position\":%s,"
      "\"distance\":%s,\"sensor_ok\":%s,\"cal\":[%.1f,%.1f],\"prog\":%lu,\"set_no\":%u,\"set_total\":%u,\"samples\":[",
      id,(unsigned long)++seq,(unsigned long)now,g_bootId,user[0]?"\"":"",user[0]?user:"null",user[0]?"\"":"",uid,name,
      exKey(ex),session,setIndex,stStateKey(state),running()&&motion.armed?"true":"false",
      running()?motion.full:0,running()?motion.half:0,running()?setTarget:target[ex],el,rt,restPlan,hold,
      running()&&!exIsReps(ex)?motion.longestHoldMs(now)/1000.0f:0.0f,running()&&motion.holding?"true":"false",
      d,ok?"true":"false",cal[ex].a,cal[ex].b,(unsigned long)progId,(unsigned)setNo(),(unsigned)plan[ex].sets);
    for(uint8_t i=0;i<sN;i++){char v[12];jnum(v,12,sCm[i]>=2&&sCm[i]<=400?sCm[i]:NAN,1);k+=snprintf(b+k,sizeof(b)-k,"%s[%lu,%s]",i?",":"",(unsigned long)sMs[i],v);}
    sN=0;
    snprintf(b+k,sizeof(b)-k,"]}");
    emitJson(b,false);
  }
};
