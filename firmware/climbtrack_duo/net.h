#pragma once
// Wi-Fi aktarimi (istege bagli). USB seri cikti HER ZAMAN devam eder; Wi-Fi yalnizca ek kanaldir.
// Olcumu bloklamamak icin HTTP gonderimi AYRI bir FreeRTOS gorevinde (cekirdek 0) calisir; loop() cekirdek 1'de.
// - Canli mesajlar kayipli: kuyruk doluysa en yenisi atlanir.
// - Set kayitlari onemli: gonderilemezse saklanir ve tekrar denenir (sunucu UNIQUE ile tekrarlari yok sayar).
// - Sunucu yaniti {"commands":["CARD 1 ...","PROG 1 ...", ...]} komutlari ana donguye geri verilir (kart -> kullanici, program).
#include "config.h"

#if ENABLE_WIFI && defined(ARDUINO_ARCH_ESP32)
#include <WiFi.h>
#include <HTTPClient.h>
#include "wifi_config.h"

#define NET_MSG_LEN 1800
#define NET_CMD_LEN 160   // PROG komutu (4 egzersizlik program) bu uzunluga sigar
struct NetMsg { bool important; char body[NET_MSG_LEN]; };
static QueueHandle_t netOut=nullptr, netCmd=nullptr;
static volatile bool netUp=false;
static NetMsg netPending[6]; static uint8_t netPendingN=0;   // gonderilemeyen set kayitlari

inline void netEnqueue(const char* json,bool important){
  if(!netOut)return;
  static NetMsg m; m.important=important; strncpy(m.body,json,NET_MSG_LEN-1); m.body[NET_MSG_LEN-1]=0;
  if(xQueueSend(netOut,&m,0)!=pdTRUE && important) Serial.println("{\"type\":\"info\",\"msg\":\"wifi queue full, set kept on USB only\"}");
}
inline bool netPollCommand(char* out,size_t n){
  if(!netCmd)return false; char b[NET_CMD_LEN];
  if(xQueueReceive(netCmd,b,0)!=pdTRUE)return false;
  strncpy(out,b,n-1); out[n-1]=0; return true;
}
static void netHandleReply(const String& r){
  // Basit ayristirma: "commands":[ "..." , "..." ]  (sunucu yalnizca guvenli ASCII komutlar gonderir)
  int p=r.indexOf("\"commands\""); if(p<0)return;
  p=r.indexOf('[',p); int end=r.indexOf(']',p); if(p<0||end<0)return;
  while(true){
    int a=r.indexOf('"',p+1); if(a<0||a>end)break; int b=r.indexOf('"',a+1); if(b<0||b>end)break;
    char cmd[NET_CMD_LEN]; String c=r.substring(a+1,b); strncpy(cmd,c.c_str(),NET_CMD_LEN-1); cmd[NET_CMD_LEN-1]=0;
    xQueueSend(netCmd,cmd,0); p=b;
  }
}
static void netTask(void*){
  static String body; static NetMsg m; uint32_t lastTry=0;
  WiFi.mode(WIFI_STA); WiFi.begin(WIFI_SSID,WIFI_PASSWORD);
  for(;;){
    netUp=WiFi.status()==WL_CONNECTED;
    if(!netUp){ if(millis()-lastTry>10000){lastTry=millis();WiFi.disconnect();WiFi.begin(WIFI_SSID,WIFI_PASSWORD);} vTaskDelay(pdMS_TO_TICKS(250)); continue; }
    vTaskDelay(pdMS_TO_TICKS(500));                // 2 Hz paket: istasyon basina ~5 canli mesaj
    body="{\"type\":\"batch\",\"messages\":["; int count=0;
    for(uint8_t i=0;i<netPendingN;i++){ if(count)body+=","; body+=netPending[i].body; ++count; }
    static NetMsg batchImportant[6]; uint8_t nImp=0;
    while(count<14 && body.length()<12000 && xQueueReceive(netOut,&m,0)==pdTRUE){
      if(count)body+=","; body+=m.body; ++count;
      if(m.important&&nImp<6)batchImportant[nImp++]=m;
    }
    if(!count)continue;
    body+="]}";
    HTTPClient http; http.setConnectTimeout(1500); http.setTimeout(2500);
    bool ok=false;
    if(http.begin(CLIMBTRACK_URL)){
      http.addHeader("Content-Type","application/json");
      http.addHeader("X-ClimbTrack-Token",CLIMBTRACK_TOKEN);
      int code=http.POST(body);
      ok=code==200;
      if(ok)netHandleReply(http.getString());
      http.end();
    }
    if(ok){ netPendingN=0; }
    else { // set kayitlarini sakla, canli mesajlari birak
      for(uint8_t i=0;i<nImp&&netPendingN<6;i++)netPending[netPendingN++]=batchImportant[i];
    }
  }
}
inline void netBegin(){
  netOut=xQueueCreate(16,sizeof(NetMsg)); netCmd=xQueueCreate(6,NET_CMD_LEN);
  xTaskCreatePinnedToCore(netTask,"ct_net",16384,nullptr,1,nullptr,0);
}
inline bool netConnected(){return netUp;}
#else
inline void netBegin(){}
inline void netEnqueue(const char*,bool){}
inline bool netPollCommand(char*,size_t){return false;}
inline bool netConnected(){return false;}
#endif
