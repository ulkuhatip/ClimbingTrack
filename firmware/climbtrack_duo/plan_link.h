#pragma once
// Antrenman plani <-> cihaz baglantisi (yalnizca veri ve mesajlar; EKRAN, MENU ve SES burada YOK).
// Mesaj bicimleri ve arayuz entegrasyonu: KOMUT_PROTOKOLU.md
//
// PC -> ESP32 (satir):  OFFER <id> <ist> <user> <ex> <hedef> <dinlenme> <set> <toplam> <P|C>
//                       APPLY <id> <ist> <user> <ex> <hedef> <dinlenme>
//                       OFFERCANCEL <id> <ist>
// ESP32 -> PC (JSON):   offer_ack | offer_reply | target_applied | offer_cancelled
//
// OLED/joystick arayuzunun kullanacagi fonksiyonlar (idx: 0 = Istasyon 1, 1 = Istasyon 2):
//   const PlanOffer* planOffer(idx)   gosterilecek ve cevap bekleyen oneri, yoksa nullptr
//   bool planAccept(idx) / planReject(idx)   sporcunun cevabi (true: PC'ye gonderildi)
//   bool planWaiting(idx)             cevap verildi, PC onayi bekleniyor
// Hedef yalnizca PC'nin APPLY komutuyla degisir: kabul edilen oneri SQLite'a yazilmadan sete aktarilmaz.
#include <Arduino.h>
#include "station.h"

extern Station st[2];
extern const uint8_t NST;

struct PlanOffer {
  uint32_t id=0;                 // 0 = bos
  char user[33]=""; uint8_t ex=0;
  float target=0, rest=0;        // tekrar ya da saniye / dinlenme (sn)
  uint8_t setNo=0, setTotal=0;   // kind 'P': toplam = programdaki tum setler
  char kind='P';                 // 'P' yeni program, 'C' hedef degisikligi
};
struct PlanSlot {
  PlanOffer offer; char answer=0; uint32_t sentAt=0;   // answer: 0 cevap yok, 'a' kabul, 'r' red
  PlanOffer apply;                                    // set surerken gelen APPLY: set bitince uygulanir
};
static PlanSlot planSlot[2];
#define PLAN_REPLY_EVERY_MS 3000

inline const PlanOffer* planOffer(uint8_t i){return i<NST&&planSlot[i].offer.id&&!planSlot[i].answer?&planSlot[i].offer:nullptr;}
inline bool planWaiting(uint8_t i){return i<NST&&planSlot[i].offer.id&&planSlot[i].answer;}

static void planSend(const char* type,uint8_t i,const PlanOffer& o,const char* extra){
  char b[300];
  snprintf(b,sizeof b,"{\"type\":\"%s\",\"offer_id\":%lu,\"station_id\":%u,\"boot\":\"%s\",\"user_id\":\"%s\",\"exercise\":\"%s\",%s}",
    type,(unsigned long)o.id,i+1,g_bootId,o.user,exKey(o.ex),extra);
  emitJson(b,true);
}
static void planSendReply(uint8_t i,uint32_t now){
  PlanSlot& p=planSlot[i]; p.sentAt=now;
  planSend("offer_reply",i,p.offer,p.answer=='a'?"\"decision\":\"accept\"":"\"decision\":\"reject\"");
}
static bool planAnswer(uint8_t i,char a){
  if(!planOffer(i))return false;
  planSlot[i].answer=a; planSendReply(i,millis()); return true;
}
inline bool planAccept(uint8_t i){return planAnswer(i,'a');}
inline bool planReject(uint8_t i){return planAnswer(i,'r');}

static void planApplied(uint8_t i,const PlanOffer& o,bool ok,const char* msg){
  char x[96]; snprintf(x,sizeof x,"\"target\":%.1f,\"rest_s\":%.0f,\"ok\":%s,\"msg\":\"%s\"",o.target,o.rest,ok?"true":"false",msg);
  planSend("target_applied",i,o,x);
}
static void planDoApply(uint8_t i,const PlanOffer& o){
  Station& s=st[i];
  s.setExercise(o.ex); s.target[o.ex]=o.target; s.restPlan=o.rest;
  planApplied(i,o,true,"");
}
static const char* planCheck(uint8_t i,const PlanOffer& o){   // nullptr = gecerli
  if(strcmp(st[i].user,o.user)!=0)return "user not at station";
  if(!(o.target>=1&&o.target<=(exIsReps(o.ex)?100:600)))return "bad target";
  if(!(o.rest>=0&&o.rest<=600))return "bad rest";
  return nullptr;
}
// Komut satiri plana aitse isler ve true dondurur (command() icinden cagrilir).
static bool planCommand(const char* line){
  unsigned long id; int n=0,no=0,tot=0; char u[33],e[12],k='P'; PlanOffer o;
  if(sscanf(line,"OFFERCANCEL %lu %d",&id,&n)==2){
    if(n<1||n>NST)return true;
    PlanSlot& p=planSlot[n-1];
    if(p.offer.id==id){p.offer=PlanOffer();p.answer=0;}
    if(p.apply.id==id)p.apply=PlanOffer();
    char b[120]; snprintf(b,sizeof b,"{\"type\":\"offer_cancelled\",\"offer_id\":%lu,\"station_id\":%d,\"boot\":\"%s\"}",id,n,g_bootId); emitJson(b,true);
    return true;
  }
  bool isOffer=!strncmp(line,"OFFER ",6), isApply=!strncmp(line,"APPLY ",6);
  if(!isOffer&&!isApply){
    // Arayuz hazir olana kadar deneme icin: kopru terminalinden PLANYES 1 / PLANNO 1
    if(sscanf(line,"PLANYES %d",&n)==1){if(n>=1&&n<=NST)planAccept(n-1);return true;}
    if(sscanf(line,"PLANNO %d",&n)==1){if(n>=1&&n<=NST)planReject(n-1);return true;}
    return false;
  }
  int got=sscanf(line+6,"%lu %d %32s %11s %f %f %d %d %c",&id,&n,u,e,&o.target,&o.rest,&no,&tot,&k);
  int ex=got>=4?exFromKey(e):-1;
  if(got<(isOffer?9:6)||!id||n<1||n>NST||ex<0){emitJson("{\"type\":\"error\",\"msg\":\"bad plan command\"}",false);return true;}
  o.id=id; strcpy(o.user,u); o.ex=ex; o.setNo=no; o.setTotal=tot; o.kind=k=='C'?'C':'P';
  uint8_t i=n-1; PlanSlot& p=planSlot[i]; const char* bad=planCheck(i,o);
  if(isOffer){
    if(!bad&&p.offer.id!=id){p.offer=o;p.answer=0;}   // ayni oneri tekrar gelirse verilen cevap silinmez
    char x[80]; snprintf(x,sizeof x,"\"ok\":%s,\"msg\":\"%s\"",bad?"false":"true",bad?bad:""); planSend("offer_ack",i,o,x);
    return true;
  }
  if(bad){planApplied(i,o,false,bad);return true;}
  if(p.offer.id==id){p.offer=PlanOffer();p.answer=0;}
  if(st[i].running()){p.apply=o;planApplied(i,o,false,"queued");return true;}
  p.apply=PlanOffer(); planDoApply(i,o);
  return true;
}
// loop() icinden her turda cagrilir; bloklamaz.
static void planLoop(uint32_t now){
  for(uint8_t i=0;i<NST;i++){
    PlanSlot& p=planSlot[i];
    // Istasyondaki sporcu degistiyse onceki sporcunun onerisi/hedefi gecersiz.
    if(p.offer.id&&strcmp(p.offer.user,st[i].user)!=0){p.offer=PlanOffer();p.answer=0;}
    if(p.apply.id&&strcmp(p.apply.user,st[i].user)!=0)p.apply=PlanOffer();
    if(p.apply.id&&!st[i].running()){PlanOffer o=p.apply;p.apply=PlanOffer();planDoApply(i,o);}
    if(p.offer.id&&p.answer&&now-p.sentAt>=PLAN_REPLY_EVERY_MS)planSendReply(i,now);   // cevap kaybolduysa tekrar
  }
}
