#pragma once
#include <cstdint>
#include <string>
#include <cstdlib>
typedef uint8_t byte;
// RC522 taklidi: kart yok (VersionReg 0x92 = modul var gibi davranir).
struct MFRC522{ enum{VersionReg=0x37}; struct{byte size=0;byte uidByte[10]={0};}uid;
  MFRC522(int,int){} void PCD_Init(){} byte PCD_ReadRegister(int){return 0x92;}
  // g_card'a hex UID yazilirsa bir kez "okunur" (duo simulasyonu).
  bool PICC_IsNewCardPresent(){return !g_card().empty();}
  bool PICC_ReadCardSerial(){std::string&c=g_card();if(c.empty())return false;uid.size=(byte)(c.size()/2);
    for(byte i=0;i<uid.size;i++)uid.uidByte[i]=(byte)strtol(c.substr(2*i,2).c_str(),nullptr,16);c.clear();return true;}
  static std::string& g_card(){static std::string s;return s;}
  void PICC_HaltA(){} void PCD_StopCrypto1(){} };
