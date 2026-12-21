// ESKI PIN PLANI (v1) - guncel devre icin firmware/climbtrack_duo/config.h ve PIN_TABLOSU.md
#pragma once
// ClimbTrack ortak pin plani - tek kaynak. Ayrintilar: /climbtrack/PIN_PLAN.md (RFID isiyle ortak)
// SADECE Deneyap Kart (v1) / Deneyap Kart 1A (v1), ESP32-WROVER-E icin.
// Kart v2 / 1A v2 (ESP32-S3) icin GECERSIZ. Kablolamadan once kart baskisini dogrulayin.
// Kullanilmayacak pinler: GPIO0, 1, 2, 3, 6-11 (flash), 12, 16-17 (PSRAM), 13 (1A'da RGB LED).

// HC-SR04 (VCC=5V). ECHO 5V verir: 1k/2k gerilim bolucu ZORUNLU.
#define PIN_TRIG       23   // D0
#define PIN_ECHO       36   // A0, sadece giris

// I2C - OLED SSD1306 (0x3C), 3V3 ile beslenir. Kartta 10k pull-up var.
#define PIN_I2C_SDA     4   // D10 (v1'de mavi LED ve IMU 0x6A ayni hatta)
#define PIN_I2C_SCL    15   // D11

// Buzzer
#define PIN_BUZZER     25   // DAC1

// RC522 RFID (SPI, 3V3!). SPI.begin(PIN_RFID_SCK,PIN_RFID_MISO,PIN_RFID_MOSI,PIN_RFID_SS)
#define PIN_RFID_SS    21   // D4
#define PIN_RFID_SCK   19   // D5
#define PIN_RFID_MISO  18   // D6
#define PIN_RFID_MOSI   5   // D7
#define PIN_RFID_RST   22   // D1

// Joystick / LED (henuz kodda kullanilmiyor, rezerve)
#define PIN_JOY_X      32   // A4, ADC1 (Wi-Fi acikken ADC2 kullanilamaz)
#define PIN_JOY_Y      33   // A5, ADC1
#define PIN_JOY_SW     26   // DAC2, INPUT_PULLUP
#define PIN_LED_STATUS 27   // D15, 220-330 ohm seri direnc
