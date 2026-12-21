# RFID (RC522) ile kullanıcı eşleme — kurulum ve test

## Ne eklendi
| Dosya | Görevi |
|---|---|
| `firmware/climbtrack/rfid_reader.h` | RC522'yi SPI ile başlatır, kartın UID'sini okur (aynı kart 3 sn içinde tekrar sayılmaz). |
| `firmware/climbtrack/climbtrack.ino` | Set aralarında kart okur, `{"type":"rfid","uid":"A1B20CD4"}` satırı yollar; set JSON'una `rfid_uid` ekler; yeni komutlar `CARDUSER`, `NAME`, `CARD UNKNOWN`. |
| `db.py` | `users` tablosuna `name` ve `rfid_uid` (benzersiz) sütunları; eski veri tabanını kayıp olmadan günceller; `register_card`, `user_by_uid`, `users`. Set kaydında `rfid_uid` varsa kullanıcı karttan belirlenir, kayıtsız kart reddedilir. |
| `users.py` | Komut satırından kart kaydı: `add`, `list`, `remove`. |
| `usb_bridge.py` | Kart okununca SQLite'ta arar, ESP32'ye `CARDUSER U01` ve `NAME Ayse` gönderir; kayıtsız kartta kayıt komutunu ekrana yazar. |
| `app.py` | `GET /api/users`, `POST /api/users` (yalnız yerel panel). Wi-Fi `/api/ingest` de kartla eşleme yapar. |
| `dashboard.html` | "Kullanıcı (RFID)" kartı ve "RFID kartları" bölümü: son okunan kart, kart kaydetme formu, kullanıcı listesi. |
| `tests/test_rfid.py` | Donanımsız testler (sahte seri port ile köprü dahil). |

## Bağlantı (yalnızca Deneyap Kart veya Deneyap Kart 1A — v1)
Kartın üzerindeki yazıdan revizyonu kontrol edin. v2 / 1A v2 için pinler farklı, bu tabloyu kullanmayın.
USB kablosu çıkarılmışken bağlayın.

| RC522 pini | Deneyap etiketi | GPIO |
|---|---|---|
| SDA (SS) | D4 | 21 |
| SCK | D5 | 19 |
| MOSI | D7 | 5 |
| MISO | D6 | 18 |
| RST | D1 | 22 |
| IRQ | bağlamayın | - |
| GND | GND | - |
| 3.3V | 3V3 | - |

- RC522 3.3 V çalışır: **5V'a bağlamayın.**
- HC-SR04 bağlantısı değişmedi (TRIG D0/GPIO23, ECHO A0/GPIO36 bölücü ile).
- GPIO23 çakışması: firmware `SPI.begin(19,18,5,21)` ile SPI pinlerini açıkça verir; IDE'de yanlışlıkla genel "ESP32 Dev Module" seçilse bile RC522 GPIO23'ü kullanmaz.
- Tüm projenin ortak pin planı (OLED, buzzer, joystick): `PIN_PLAN.md`.

## Kurulum
1. Arduino IDE → Library Manager → **"MFRC522" (GithubCommunity)** kütüphanesini kurun.
2. `firmware/climbtrack/climbtrack.ino` yükleyin. Serial Monitor (115200) açılışta `RFID: RC522 ready (version 0x92)` (veya 0x91/0x88) yazmalı. `NOT FOUND` yazarsa kabloları ve 3.3V'u kontrol edin; sistem RFID'siz çalışmaya devam eder.
3. Serial Monitor'ü kapatın, Python tarafı:
```powershell
.venv\Scripts\python.exe app.py --demo
# ikinci terminal
.venv\Scripts\python.exe usb_bridge.py --port COM3 --source bench
```
4. Kartı okutun. Köprü `RFID: unknown card A1B20CD4. Register: ...` yazar. Kaydedin (iki yoldan biri):
```powershell
.venv\Scripts\python.exe users.py add A1B20CD4 U01 "Ayse"
.venv\Scripts\python.exe users.py add 5F3A9C21 U02 "Mert"
.venv\Scripts\python.exe users.py list
```
   veya panelde "RFID kartları" bölümünde UID otomatik dolar → kullanıcı kodu + isim → **Kartı kaydet**.
5. Kartı tekrar okutun: köprü `RFID: A1B20CD4 -> U01 Ayse`, ESP32 `USER=U01 (RFID)` yazar, panelde "Kullanıcı (RFID)" adı gösterir. Sonra her zamanki `SESSION ... START ... STOP` akışı; set U01 adına kaydedilir.

## Kurallar
- Kart yalnızca set aralarında okunur; çalışan set sırasında kullanıcı değişmez.
- Elle `USER U05` yazılırsa kart bağı silinir, set U05'e yazılır.
- Kayıtsız kartla yapılan set **kaydedilmez** (yanlış kişiye yazılmasın diye). Önce kartı kaydedin.
- Bir kart tek kullanıcıya aittir; başka kullanıcıya kaydedilirse eski kullanıcıdan alınır. Kullanıcı başına bir kart.
- İsimler OLED için ASCII'ye çevrilir (Ayşe → Ayse), en fazla 20 karakter. Gerçek isim yerine takma ad da kullanılabilir.

## Test durumu
- Bilgisayarda: `python tests/test_rfid.py` ve `python tests/test_app.py` geçti. Firmware mantığı Arduino olmadan, taklit kütüphanelerle derlenip çalıştırıldı.
- **Fiziksel olarak test edilmedi:** gerçek RC522 okuma, Deneyap çekirdeğiyle derleme, Wi-Fi üzerinden kartlı set kaydı. İlk donanım denemesinde bunları doğrulayın.
