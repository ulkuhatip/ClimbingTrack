#pragma once
// RC522 RFID reader (SPI). Library: "MFRC522" by GithubCommunity (Arduino Library Manager).
// Pins come from pins.h (shared with OLED/buzzer work) when present; fallbacks below are the SAME
// approved plan for Deneyap Kart / Kart 1A (v1). RC522 is a 3.3 V part: never power it from 5 V.
#include <SPI.h>
#include <MFRC522.h>
#if defined(__has_include)
#if __has_include("pins.h")
#include "pins.h"
#endif
#endif
#ifndef PIN_RFID_SCK
#define PIN_RFID_SCK 19   // D5
#endif
#ifndef PIN_RFID_MISO
#define PIN_RFID_MISO 18  // D6
#endif
#ifndef PIN_RFID_MOSI
#define PIN_RFID_MOSI 5   // D7
#endif
#ifndef PIN_RFID_SS
#define PIN_RFID_SS 21    // D4 (RC522 "SDA")
#endif
#ifndef PIN_RFID_RST
#define PIN_RFID_RST 22   // D1
#endif

static MFRC522 rfid(PIN_RFID_SS, PIN_RFID_RST);
static bool rfidOk = false;
static String rfidLastUid;
static uint32_t rfidLastSeen = 0, rfidLastPoll = 0;

// Returns true when the RC522 answers with a known version register value.
inline bool rfidSetup() {
  // Explicit pins: with a generic "ESP32 Dev Module" board definition the default MOSI is GPIO23,
  // which is the HC-SR04 TRIG pin in this project.
  SPI.begin(PIN_RFID_SCK, PIN_RFID_MISO, PIN_RFID_MOSI, PIN_RFID_SS);
  rfid.PCD_Init();
  delay(5);
  byte v = rfid.PCD_ReadRegister(MFRC522::VersionReg);
  rfidOk = (v != 0x00 && v != 0xFF);
  Serial.printf("RFID: %s (version 0x%02X)\n", rfidOk ? "RC522 ready" : "RC522 NOT FOUND - check wiring/3.3V", v);
  return rfidOk;
}

// Polls at most every 150 ms. Writes the card UID as uppercase hex into `uid` and returns true once
// per new card; the same card is ignored for 3 s so holding it on the reader does not repeat.
inline bool rfidPoll(String &uid) {
  uint32_t now = millis();
  if (!rfidOk || now - rfidLastPoll < 150) return false;
  rfidLastPoll = now;
  if (!rfid.PICC_IsNewCardPresent() || !rfid.PICC_ReadCardSerial()) return false;
  char hex[2 * 10 + 1];
  byte n = rfid.uid.size > 10 ? 10 : rfid.uid.size;
  for (byte i = 0; i < n; i++) snprintf(hex + 2 * i, 3, "%02X", rfid.uid.uidByte[i]);
  hex[2 * n] = 0;
  rfid.PICC_HaltA();
  rfid.PCD_StopCrypto1();
  String s(hex);
  if (s == rfidLastUid && now - rfidLastSeen < 3000) { rfidLastSeen = now; return false; }
  rfidLastUid = s; rfidLastSeen = now;
  uid = s;
  return true;
}
