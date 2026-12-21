#pragma once
// RC522 RFID (SPI). Kutuphane: "MFRC522" (GithubCommunity / miguelbalboa), Arduino Library Manager.
// Pinler arkadasin devresiyle ayni: SS=D4, RST=D12, SPI = kart tanimindaki SCK/MISO/MOSI (D5/D6/D7).
// RC522 3.3 V modulu: 5V'a BAGLAMAYIN.
#include <SPI.h>
#include <MFRC522.h>
#include "config.h"

static MFRC522 rfid(PIN_RFID_SS, PIN_RFID_RST);
static bool rfidOk=false;
static char rfidLastUid[21]="";
static uint32_t rfidLastSeen=0, rfidLastPoll=0;

inline bool rfidSetup(){
#if ENABLE_RFID
  SPI.begin(SCK, MISO, MOSI, PIN_RFID_SS);   // arkadasin kodundaki ile ayni cagri
  rfid.PCD_Init();
  uint8_t v=rfid.PCD_ReadRegister(MFRC522::VersionReg);
  rfidOk=(v!=0x00&&v!=0xFF);
  Serial.printf("{\"type\":\"info\",\"msg\":\"RFID %s (version 0x%02X)\"}\n",rfidOk?"RC522 ready":"RC522 NOT FOUND - check wiring/3.3V",v);
#endif
  return rfidOk;
}
// En fazla 150 ms'de bir yoklar (birkac ms surer). Yeni kartta true; ayni kart 3 sn boyunca tekrar bildirilmez.
// UID: bosluksuz buyuk harf hex. Arkadasin "62 68 5B 51" yazimi = "62685B51".
inline bool rfidPoll(char* uid,uint32_t now){
#if ENABLE_RFID
  if(!rfidOk||now-rfidLastPoll<150)return false;
  rfidLastPoll=now;
  if(!rfid.PICC_IsNewCardPresent()||!rfid.PICC_ReadCardSerial())return false;
  uint8_t n=rfid.uid.size>10?10:rfid.uid.size; char hex[21];
  for(uint8_t i=0;i<n;i++)snprintf(hex+2*i,3,"%02X",rfid.uid.uidByte[i]);
  hex[2*n]=0;
  rfid.PICC_HaltA(); rfid.PCD_StopCrypto1();
  if(strcmp(hex,rfidLastUid)==0&&now-rfidLastSeen<3000){rfidLastSeen=now;return false;}
  strcpy(rfidLastUid,hex); rfidLastSeen=now; strcpy(uid,hex);
  return true;
#else
  (void)uid;(void)now;return false;
#endif
}
