#pragma once
// ClimbTrack Duo: tek ESP32, iki HC-SR04 istasyonu. Ayarlarin tek yeri.
// Kart: Deneyap Kart (v1) veya Deneyap Kart 1A (v1), ESP32-WROVER-E.
// Arduino IDE kart secimi: "Deneyap Kart" ya da "Deneyap Kart 1A" (D0/D12/A0 gibi adlar kart tanimindan gelir).
// Pin adlari arkadasinin calisan devresiyle AYNI (firmware/arkadas_orijinal/arkadas_orijinal.ino).
// GPIO karsiliklari ve cakisma analizi: PIN_TABLOSU.md

// ---------------- Ozellik anahtarlari ----------------
#ifndef ENABLE_STATION2
#define ENABLE_STATION2 1   // 0: tek sensor (sadece Istasyon 1). Ikinci HC-SR04 takili degilse 0 yapin.
#endif
#ifndef ENABLE_WIFI
#define ENABLE_WIFI 1       // 1: wifi_config.h gerekir (wifi_config.h.example dosyasini kopyalayin)
#endif
#ifndef ENABLE_OLED
#define ENABLE_OLED 1
#endif
#ifndef ENABLE_RFID
#define ENABLE_RFID 1
#endif
#ifndef ENABLE_JOYSTICK
#define ENABLE_JOYSTICK 1   // joystick takili degilse 0: bos analog pinler rastgele menu olayi uretir
#endif
#ifndef ENABLE_BUZZER
#define ENABLE_BUZZER 1
#endif
#define BUZZER_PASSIVE 0    // arkadasin kodu digitalWrite kullaniyor = AKTIF buzzer. Pasif buzzer ise 1.
#define OLED_ADDR 0x3C

// ---------------- Pinler (arkadasin devresi, DEGISTIRMEYIN) ----------------
// Deneyap Kart / 1A v1 GPIO karsiligi parantez icinde.
#define PIN_RFID_RST   D12  // (GPIO13) 1A v1'de dahili RGB LED de bu hatta: RST sirasinda LED titreyebilir, zararsiz
#define PIN_RFID_SS    D4   // (GPIO21) SPI: SCK=D5(19) MISO=D6(18) MOSI=D7(5) kart tanimindan
#define PIN_TRIG1      D0   // (GPIO23) Istasyon 1 TRIG
#define PIN_ECHO1      D1   // (GPIO22) Istasyon 1 ECHO, 1k/2k gerilim bolucu ZORUNLU
#define PIN_JOY_X      A0   // (GPIO36) sadece giris, ADC1 (Wi-Fi ile uyumlu)
#define PIN_JOY_Y      A1   // (GPIO39) sadece giris, ADC1
#define PIN_JOY_SW     D14  // (GPIO14) INPUT_PULLUP
#define PIN_BUZZER     D15  // (GPIO27)
// OLED I2C: kart tanimindaki varsayilan Wire pinleri SDA=D10(GPIO4), SCL=D11(GPIO15) (arkadasin kodu gibi)

// ---------------- Ikinci HC-SR04 (fiziksel devrede test edilen baglanti) ----------------
#define PIN_TRIG2      D9   // (GPIO2)  ACILIS (strapping) PINI: yukleme icin LOW/bosta olmali. Riskler: PIN_TABLOSU.md
#define PIN_ECHO2      D13  // (GPIO12) ACILIS (strapping) PINI: acilista HIGH olursa kart baslamaz. 1k/2k bolucu ZORUNLU (2k GND'ye: acilista LOW tutar)
// Acilis sorunu olursa strapping olmayan yedek: TRIG2=A4 (GPIO32), ECHO2=A3 (GPIO35, yalnizca giris).

// ---------------- Olcum zamanlamasi ----------------
// Sensorler SIRAYLA tetiklenir: her yuva (slot) tek bir sensore aittir; diger sensorun yankisi beklenmez.
#if ENABLE_STATION2
#define SENSOR_SLOT_MS 40   // 2 sensor: her sensor 80 ms'de bir (12.5 Hz)
#else
#define SENSOR_SLOT_MS 70   // 1 sensor: HC-SR04 icin >=60 ms cevrim onerilir
#endif
#define ECHO_MAX_US 25000   // ~4.3 m; daha uzun yanki = gecersiz
#define LIVE_EVERY_MS 200   // canli JSON (istasyon basina 5 Hz, araya giren tum ornekler mesaja eklenir)
#define MENU_TIMEOUT_MS 20000

// ---------------- Bilinen RFID kartlari (arkadasin kodundan) ----------------
// PC baglantisi olmasa bile kart -> kullanici atamasi calissin diye. PC'deki SQLite kaydi her zaman onceliklidir.
struct KnownCard { const char* uid; const char* user; const char* name; };
static const KnownCard KNOWN_CARDS[] = {
  {"62685B51", "U01", "User 1"},   // arkadasin kodunda "62 68 5B 51"
  {"E0544558", "U02", "User 2"},   // arkadasin kodunda "E0 54 45 58"
};
