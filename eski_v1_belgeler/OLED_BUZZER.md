# OLED + Buzzer entegrasyonu (firmware/climbtrack)

**Durum:** Kod yazıldı ve bilgisayarda (g++ ile, Arduino taklit dosyalarıyla) mantık testi geçti.
**Gerçek Deneyap Kart'a yüklenmedi, ESP32 derleyicisiyle derlenmedi, ekran ve buzzer fiziksel olarak test edilmedi.**

## Dosyalar
| Dosya | Görev |
|---|---|
| `firmware/climbtrack/pins.h` | Tüm pinler tek yerde (RFID işiyle ortak, `climbtrack/PIN_PLAN.md` ile aynı) |
| `firmware/climbtrack/feedback.h` | OLED ekranları + buzzer ses desenleri, bloklamayan (delay yok) |
| `firmware/climbtrack/climbtrack.ino` | Mevcut kod, sadece 8 küçük kanca eklendi (ölçüm/tekrar mantığı değişmedi, seri çıktı formatı aynı) |
| `tests/feedback_test.cpp` + `tests/stub/` | Bilgisayarda çalışan mantık testi |

## Kurulum
1. Arduino IDE → Kart: **Deneyap Kart** (veya kartınız 1A ise Deneyap Kart 1A). *ESP32 Dev Module seçmeyin.*
2. Library Manager → **U8g2** (olikraus) kurun.
3. `firmware/climbtrack` klasörünü açıp yükleyin. Serial Monitor 115200, Newline. Açılışta `OLED OK` ya da `OLED bulunamadi` yazmalı.

Test (bilgisayarda):
```
g++ -std=c++17 -Itests/stub -Ifirmware/climbtrack tests/feedback_test.cpp -o ft && ./ft
```

## Bağlantı (güç kapalıyken)
Varsayım: Deneyap Kart v1 / 1A v1 (ESP32-WROVER-E). v2 kartlarda GEÇERSİZ.

**OLED (I2C, 4 pin):** VCC → 3V3, GND → GND, SDA → D10 (GPIO4), SCL → D11 (GPIO15). Kartta pull-up var, ekstra direnç gerekmez.

**Buzzer:** + (uzun bacak / “+” işareti) → DAC1 (GPIO25), − → GND.
- Pasif buzzer (sabit voltajda ses çıkarmaz, “tık” eder): `BUZZER_PASSIVE 1` (varsayılan).
- Aktif buzzer (3.3V verince kendi öter): `feedback.h` içinde `BUZZER_PASSIVE 0`.
- Büyük/manyetik buzzer veya 5V modül ise: GPIO25 → 1kΩ → NPN (2N2222/BC547) baz, emitör GND, buzzer 5V ile kollektör arasına.

Ayarlar `feedback.h` başında: `ENABLE_OLED`, `ENABLE_BUZZER`, `OLED_SH1106` (1.3" ekran ise 1), `OLED_ADDR` (0x3C/0x3D).

## Ekranlar
- **Bekleme / menü:** joystick menüsü (Kullanıcı, Egzersiz, Hedef, Dinlenme planı, SET BASLAT); seçili satırda `>`.
- **Barfiks:** büyük tekrar sayısı, “/ hedef”, YUKARI/AŞAĞI, ilerleme çubuğu.
- **Hang:** anlık tutuş süresi (s), “/ hedef s”, TUTUS/BEKLE, ilerleme çubuğu.
- **Set sonu (3 s):** “SET n BITTI”, gerçekleşen / hedef, HEDEF TAMAM / Hedef altında / GECERSIZ.
- **Dinlenme:** geri sayım, süre bitince “+sn” ile aşım.
- Her ekranın altında canlı mesafe (cm) ya da `NO ECHO`.

## Sesler
| Olay | Ses |
|---|---|
| START | iki kısa, yükselen |
| Barfiks her tekrar | kısa tık |
| Hedef tekrar / hedef tutuş süresine ulaşıldı | 2 kısa + 1 uzun tiz |
| Hang tutuş başladı / bitti | kısa orta / kısa pes |
| Hang hedefine son 3, 2, 1 sn | tık |
| Set bitti (STOP) | uzun bip |
| Geçersiz set | iki pes uzun bip |
| Dinlenmede 10 sn kaldı | çift bip |
| Dinlenme son 3, 2, 1 sn | tık |
| Dinlenme bitti | iki uzun |

Geri sayım `REST` komutuyla (veya joystick menüsünden) ayarlanan **planlanan** dinlenmedir ve set biter bitmez başlar. **Gerçekte geçen dinlenme** ayrıca ölçülür (önceki STOP → bu START), ekranda "gecen Ns" olarak görünür ve JSON'a `rest_before_s` + `rest_measured:true` olarak yazılır. Ayrıntı: `JOYSTICK_DINLENME.md`.

## Sınırlamalar
- Hang modunda ölçülen şey, sensöre yakın pozisyonda kalma süresidir. Gerçek yük ya da tutuş ölçümü değildir.
- Ekran her 150 ms'de bir yenilenir. I2C 400 kHz'de bir yenileme yaklaşık 25 ms sürer, 80 ms'lik ölçüm döngüsünü bozmaması beklenir ama kartta doğrulanmadı.
- Pasif buzzer `tone()` ile sürülüyor. Deneyap çekirdeğinin sürümünde `tone()` yoksa ya da LEDC kanalı RFID/başka kodla çakışırsa derleme hatası çıkabilir, `BUZZER_PASSIVE 0` geçici çözümdür.
