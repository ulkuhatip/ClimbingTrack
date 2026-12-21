# Güncel pin bağlantı tablosu (iki istasyon)

**Esas alınan:** arkadaşının çalışan devresi (`firmware/arkadas_orijinal/arkadas_orijinal.ino`). Bu kablolar **değiştirilmedi**. İkinci HC-SR04, ekibin fiziksel devrede kurup iki sensörle test ettiği bağlantıyı kullanır: **TRIG D9, ECHO D13** (21.12.2026 güncellemesi; önceki plan A4/A3 idi).
Sabitlerin tek yeri: `firmware/climbtrack_duo/config.h`.

GPIO karşılıkları resmî Deneyap Arduino çekirdeğinden (`variants/deneyapkart` ve `variants/deneyapkart1A`, `pins_arduino.h`) alındı. **Deneyap Kart (v1)** ile **Deneyap Kart 1A (v1)** için aynıdır. İkisi de ESP32-WROVER-E kullanır.
v2 kartlarda (ESP32-S3) aynı D/A etiketleri **farklı** GPIO'lara gider. Firmware D/A adlarını kullandığı için yine derlenir, ama aşağıdaki çakışma analizi v2 için geçerli değildir.

## Önce kartı doğrulayın (5 dakika)
1. Kartın üstündeki baskıyı okuyun: "Deneyap Kart" mı, "Deneyap Kart 1A" mı? "v2" yazıyor mu? Modülün üstünde "ESP32-WROVER-E" yazmalı.
2. Arduino IDE'de aynı kartı seçin (Araçlar → Kart → Deneyap Geliştirme Kartları → Deneyap Kart / Deneyap Kart 1A).
3. `firmware/sensor_test` yükleyin. Serial Monitor (115200) iki satır sütunu gösterir: `S1 ... cm  S2 ... cm`.

## Tablo

| Bileşen | Sinyal | Kart etiketi | GPIO (v1) | Durum | Not |
|---|---|---|---|---|---|
| HC-SR04 #1 (İstasyon 1) | VCC | 5V | – | mevcut | |
| | TRIG | **D0** | 23 | mevcut | doğrudan bağlanabilir (3.3 V tetik HC-SR04 için yeterli) |
| | ECHO | **D1** | 22 | mevcut | **1 kΩ / 2 kΩ gerilim bölücü ZORUNLU** (aşağıya bakın) |
| | GND | GND | – | mevcut | |
| HC-SR04 #2 (İstasyon 2) | VCC | 5V | – | mevcut (test edildi) | |
| | TRIG | **D9** | 2 | mevcut (test edildi) | ⚠ **açılış (strapping) pini**: yükleme modunda LOW/boşta olmalı (aşağıya bakın) |
| | ECHO | **D13** | 12 | mevcut (test edildi) | ⚠ **açılış (strapping) pini**: açılışta HIGH olursa kart başlamaz. **Bölücü ZORUNLU** (2 kΩ GND'ye: hattı LOW tutar) |
| | GND | GND | – | mevcut (test edildi) | |
| RC522 RFID | SDA (SS) | **D4** | 21 | mevcut | |
| | RST | **D12** | 13 | mevcut | 1A v1'de dahili RGB LED de GPIO13'te: reset anında LED kısa titreyebilir, zararsız |
| | SCK | D5 | 19 | mevcut | kart tanımının varsayılan SPI pinleri (arkadaşın `SPI.begin(SCK,MISO,MOSI,SS)` çağrısı) |
| | MOSI | D7 | 5 | mevcut | |
| | MISO | D6 | 18 | mevcut | |
| | 3.3V / GND | 3V3 / GND | – | mevcut | **5V'a bağlamayın** |
| OLED SSD1306 (I2C, 0x3C) | SDA | D10 | 4 | mevcut | kart tanımının varsayılan Wire pinleri (Adafruit kütüphanesi) |
| | SCL | D11 | 15 | mevcut | |
| | VCC / GND | 3V3 / GND | – | mevcut | |
| Joystick | VRx | **A0** | 36 | mevcut | yalnızca giriş, ADC1 (Wi-Fi açıkken çalışır) |
| | VRy | **A1** | 39 | mevcut | yalnızca giriş, ADC1 |
| | SW | **D14** | 14 | mevcut | `INPUT_PULLUP` |
| | +5V/VCC | **3V3** | – | kontrol edin | 5V verilirse analog çıkış 3.3 V'u aşar |
| Buzzer | + | **D15** | 27 | mevcut | arkadaşın kodu `digitalWrite` kullanıyor: **aktif buzzer** varsayıldı (`BUZZER_PASSIVE 0`) |

### Echo gerilim bölücü (her iki sensör için ayrı ayrı)
```
HC-SR04 ECHO ──[ 1 kΩ ]──●──── ESP32 pini (D1 / D13)
                         │
                       [ 2 kΩ ]
                         │
                        GND
```
5 V × 2k/(1k+2k) = 3.33 V. 2 kΩ yoksa: 2 × 1 kΩ seri (2k) veya 1k/1.8k da kullanılabilir. 4.7k/10k de olur (3.4 V) ama 10k/10k (2.5 V) bazı kartlarda sınırda kalabilir. **Kablolamadan önce bölücü çıkışını multimetreyle ölçün: 3.4 V'u geçmemeli.**

Arkadaşın mevcut devresinde birinci sensörün Echo hattında bölücü olup olmadığını **kontrol edin**. Kodda bu bilgi yok. Yoksa takın: ESP32 pinleri 5 V toleranslı değildir.

## Çakışma analizi (Deneyap Kart / 1A v1)
| Kontrol | Sonuç |
|---|---|
| Aynı GPIO iki işte mi? | Hayır. Kullanılan GPIO'lar: 2, 4, 5, 12, 13, 14, 15, 18, 19, 21, 22, 23, 27, 36, 39. Hepsi farklı. |
| Flash / PSRAM pinleri (6–11, 16–17) | Kullanılmıyor. |
| Boot strapping pinleri (0, 2, 5, 12, 15) | GPIO0 (BOOT düğmesi) kullanılmıyor. **GPIO2 (D9, TRIG2) ve GPIO12 (D13, ECHO2) kullanılıyor**: riskler aşağıdaki bölümde. GPIO15 (OLED SCL) ve GPIO5 (MOSI) de strapping pinidir; I2C pull-up ve SPI kullanımı açılışı bozmaz (arkadaşın devresi zaten böyle çalışıyor). |
| USB seri (1, 3) | Kullanılmıyor. |
| ADC2 + Wi-Fi | Joystick ADC1'de (36, 39). Wi-Fi açıkken de okunur. |
| Eski v1 pin planı | Eski planda Echo A0'daydı. **Artık A0 joystick X.** Eski `firmware/climbtrack` bu devrede kullanılmamalı. |
| GPIO13 (RST) | 1A v1'de RGB LED veri hattı. RST hattının LED'i etkilemesi beklenir, işlevi bozmaz. Sorun olursa RST'yi DAC2 (GPIO26) pinine alıp `config.h` içinde `PIN_RFID_RST` değiştirilebilir. |

## D9 (GPIO2) ve D13 (GPIO12) açılış pini riskleri
GPIO karşılıkları resmî kart tanımından (espressif/arduino-esp32 `variants/deneyapkart` ve `variants/deneyapkart1A`, `pins_arduino.h`): `D9 = 2`, `D13 = 12`, iki kartta da aynı. ESP32, reset/güç verildiği anda bu pinlerin seviyesini okuyarak nasıl açılacağına karar verir. Ekibin testinde iki sensör çalıştı; aşağıdakiler **çalışırken değil, açılış ve yükleme anında** ortaya çıkabilecek risklerdir.

| Pin | Açılışta ne belirler | Risk | Belirti | Önlem |
|---|---|---|---|---|
| **D13 = GPIO12** (ECHO2, giriş) | Flash/PSRAM besleme gerilimi (VDD_SDIO). LOW = 3.3 V (WROVER-E için doğru), HIGH = 1.8 V | Reset anında ECHO hattı HIGH ise kart flash'ı yanlış gerilimle açar | Kart açılmaz veya sürekli yeniden başlar; Serial'de `flash read err` benzeri açılış hatası | 1k/2k bölücü takılı kalsın: 2 kΩ direnç hattı GND'ye çeker. Hatta **harici pull-up koymayın**, ECHO'yu bölücüsüz bağlamayın. Açılmazsa: USB'yi çıkarıp tekrar takın (HC-SR04 boştayken ECHO LOW'dur) |
| | | HC-SR04 bir ölçümün ortasındayken (yankı ≤ ~38 ms HIGH) reset düğmesine basılırsa | Nadiren tek seferlik açılmama | Reset'e bir kez daha basın |
| **D9 = GPIO2** (TRIG2, çıkış) | Yükleme (download) modu: GPIO0 LOW iken GPIO2 de LOW veya boşta olmalı | TRIG hattını HIGH'a çeken bir şey (modül/klon kartta pull-up, yanlış kablo) yüklemeyi engeller | Arduino IDE: `Failed to connect to ESP32` / `Wrong boot mode detected` | Yükleme başarısızsa ikinci sensörün **TRIG kablosunu yükleme sırasında çıkarın**, yükleme bitince takın. Normal açılışta GPIO2'nin seviyesi önemli değildir |
| | | Açılışta GPIO2 kısa süre değişebilir | HC-SR04 bir kez boşuna tetiklenebilir | Zararsız: set başlatılmadan yapılan ölçümler tekrar olarak sayılmaz |

Diğer notlar:
- Kart tanımında aynı GPIO'ların başka adları da var: Deneyap Kart'ta GPIO12 `MICD` (dahili mikrofon veri hattı); Deneyap Kart 1A'da GPIO2 `SDMI` ve GPIO12 `SDCS` (SD kart hatları). Bu projede **dahili mikrofon ve SD kart kullanılmamalı**, 1A'da SD kart yuvası **boş** kalmalı (takılı kart GPIO12'yi açılışta HIGH'a çekebilir).
- GPIO2 ve GPIO12 ADC2 kanallarıdır; bu projede yalnızca dijital kullanıldıkları için Wi-Fi ile çakışmaz. Kesme (interrupt) GPIO12'de sorunsuz çalışır.
- Son çare (kalıcı, **geri alınamaz**): `espefuse.py set_flash_voltage 3.3V` ile GPIO12'nin açılış etkisi kapatılabilir. Ders projesi için önerilmez; önce aşağıdaki yedek pinleri deneyin.

### Açılış sorunu yaşanırsa: strapping olmayan yedek pinler
Kablolar: TRIG2 → **A4 (GPIO32)**, ECHO2 → bölücü → **A3 (GPIO35, yalnızca giriş)**. `config.h` içinde `PIN_TRIG2 A4`, `PIN_ECHO2 A3`; `sensor_test.ino` içinde `TRIG2=A4, ECHO2=A3`. Diğer boş seçenekler: DAC1 (GPIO25), DAC2 (GPIO26), A5 (GPIO33), A2 (GPIO34, yalnızca giriş). Echo için yalnızca-giriş pinleri (34, 35) tercih edin.

## Yerleşim önerisi (girişimi azaltmak için)
- Firmware iki sensörü **sırayla** tetikler (40 ms arayla, her sensör 80 ms'de bir ölçer). Aynı anda ses göndermezler.
- Yine de iki sensörü birbirine bakmayacak şekilde, en az ~1 m aralıkla ve paralel yerleştirin. Sert yüzeyler (masa, duvar) yansımayı artırır.
