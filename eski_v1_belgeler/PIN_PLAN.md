> **ESKİ (v1) pin planı.** Güncel devre arkadaşının bağlantılarıdır: bkz. `PIN_TABLOSU.md`.

# ClimbTrack ortak pin planı (RFID kısmı kullanıcı tarafından onaylandı 21.12.2026; sabitler firmware/climbtrack/pins.h içinde)

Kaynak: Deneyap resmî Arduino çekirdeği `variants/deneyapkart` ve `variants/deneyapkart1A` pins_arduino.h
(https://github.com/deneyapkart/deneyapkart-arduino-core). Aşağıdaki D/A etiketlerinin GPIO karşılıkları
Deneyap Kart (v1, ESP32-WROVER-E) ve Deneyap Kart 1A (v1) için AYNIDIR. Kart v2 / 1A v2 için GEÇERLİ DEĞİL.
Kartın üzerindeki baskıdan revizyonu doğrulamadan kablolamayın.

## GPIO23 "çakışması" hakkında
Genel ESP32 kartlarında (ESP32 Dev Module) varsayılan VSPI MOSI = GPIO23'tür; HC-SR04 TRIG de D0 = GPIO23'te.
Deneyap çekirdeğinde ise donanım SPI pinleri: MOSI=D7(GPIO5), MISO=D6(GPIO18), SCK=D5(GPIO19), SS=D4(GPIO21).
Çözüm: TRIG D0'da kalır, firmware `SPI.begin(19,18,5,21)` ile SPI pinlerini AÇIKÇA verir. Böylece Arduino IDE'de
yanlışlıkla genel "ESP32 Dev Module" seçilse bile RC522 GPIO23'e dokunmaz.

## Tablo
| Bileşen | Sinyal | Kart etiketi | GPIO | Not |
|---|---|---|---|---|
| HC-SR04 | TRIG | D0 | 23 | Mevcut, değişmedi |
| HC-SR04 | ECHO | A0 | 36 | Mevcut; 1k/2k bölücü ZORUNLU (5V Echo) |
| HC-SR04 | VCC | 5V | - | |
| RC522 | SDA (SS) | D4 | 21 | SPI SS |
| RC522 | SCK | D5 | 19 | SPI SCK |
| RC522 | MOSI | D7 | 5 | SPI MOSI (strapping pini, SPI için sorun değil) |
| RC522 | MISO | D6 | 18 | SPI MISO |
| RC522 | RST | D1 | 22 | |
| RC522 | IRQ | boş | - | kullanılmıyor |
| RC522 | 3.3V | 3V3 | - | 5V'A BAĞLAMAYIN |
| OLED SSD1306 | SDA | D10 | 4 | I2C (kartta 10k pull-up; v1'de mavi LED ve IMU 0x6A aynı hatta, OLED 0x3C ile çakışmaz) |
| OLED SSD1306 | SCL | D11 | 15 | I2C |
| OLED | VCC | 3V3 | - | |
| Buzzer | + (sinyal) | DAC1 | 25 | Aktif buzzer ise doğrudan / akım > 12 mA ise transistör |
| Joystick | VRx | A4 | 32 | ADC1 (Wi-Fi açıkken ADC2 kullanılamaz) |
| Joystick | VRy | A5 | 33 | ADC1 |
| Joystick | SW | DAC2 | 26 | INPUT_PULLUP |
| LED | durum LED'i | D15 | 27 | 220–330 Ω seri direnç (1A'da SD kart CLK; SD kullanılmıyorsa serbest) |
| Yedek | ek buton | A3 / A2 | 35 / 34 | sadece giriş, dahili pull-up YOK: harici 10k pull-up gerekir |

## Kaçınılacak pinler
- GPIO0 (D8, BOOT butonu), GPIO2 (D9), GPIO12 (D13, flash voltaj strapping), GPIO1/3 (USB seri TX/RX).
- 1A v1'de GPIO13 (D12) dahili RGB LED.
- GPIO6–11 flash, WROVER-E'de GPIO16/17 PSRAM: kullanmayın.
