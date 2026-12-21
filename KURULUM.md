# Kurulum rehberi (iki istasyonlu ClimbTrack)

Sıra önemli: **önce tek sensörle çalıştırın, sonra ikinci sensörü ekleyin.**

## 0. Gerekenler
- Windows/macOS/Linux bilgisayar, Python 3.10+ (python.org), Arduino IDE 2.x
- Arduino IDE → Kart Yöneticisi: **esp32 by Espressif** (Deneyap Kart tanımları bunun içinde; test edilen sürüm 3.0.7) ya da Deneyap'ın kendi kart paketi
- Kütüphane Yöneticisi: **Adafruit SSD1306**, **Adafruit GFX Library** (Adafruit BusIO ile birlikte gelir), **MFRC522** (GithubCommunity). Arkadaşın kodu da bunları kullanıyordu.

## 1. Python tarafı
```powershell
cd ClimbTrack
py -m venv .venv
.venv\Scripts\Activate.ps1          # engellenirse komutları .venv\Scripts\python.exe ile çalıştırın
python -m pip install -r requirements.txt
python users.py seed-team           # arkadaşın iki kartı: 62685B51 -> U01, E0544558 -> U02 (isimleri sonra değiştirin)
python run_tests.py                 # tüm yazılım testleri (C++ testleri için g++ gerekir, yoksa atlanır)
python app.py --demo                # sentetik veriyi yükler, 4 egzersiz modelini eğitir, paneli açar
```
Tarayıcı: http://127.0.0.1:8000. Kart isimleri: `python users.py add 62685B51 U01 "Ayşe"`.

## 2. Donanım: adım 1, tek sensör (mevcut devre)
1. Güç kesikken arkadaşın devresini `PIN_TABLOSU.md` ile karşılaştırın. **Echo hattında 1k/2k bölücü var mı?** Yoksa takın.
2. `firmware/sensor_test/sensor_test.ino` yükleyin. Serial Monitor 115200: `S1 23.4 cm  S2 NO_ECHO` (ikinci sensör takılı değilken normal). Kartonu 20, 40, 60 cm'ye koyup cetvelle karşılaştırın.
3. `firmware/climbtrack_duo/config.h` içinde `#define ENABLE_STATION2 0` yapın, `climbtrack_duo.ino` yükleyin.
4. Serial Monitor'de `{"type":"hello",...,"stations":1}` görmelisiniz. OLED: sol yarı İstasyon 1, sağda "2.sensor kapali".
5. Kartı okutun → OLED'de "IST1: User 1". Joystick bas → menü → `[ SET BASLAT ]` → bas. Kartonla 3 şınav hareketi (32 cm üst, 18 cm alt), tekrar bip, sonra menüden `[ SET BITIR ]`.
6. Serial Monitor'ü **kapatın**, köprüyü açın: `python usb_bridge.py --port COM3 --source bench --quiet`. Panelde İstasyon 1 canlı hareket eder, set tabloya düşer.

## 3. Donanım: adım 2, ikinci sensör
1. Güç kesikken ikinci HC-SR04: VCC→5V, GND→GND, TRIG→**A4**, ECHO→**1k/2k bölücü**→**A3**.
2. `sensor_test` ile iki sütunun da ölçtüğünü doğrulayın.
3. `config.h`: `ENABLE_STATION2 1`, yeniden yükleyin. `"stations":2`.
4. OLED'de joystick SAĞ/SOL = istasyon seçimi (seçili başlık ters renkli). **RFID kartı daima seçili istasyona atanır.** İkinci kartı okutmadan önce İstasyon 2'yi seçin.

## 4. Kalibrasyon (her egzersiz ve her istasyon için ayrı)
Menüde `Kal UST/ALT` (şınav, squat) veya `Kal MIN/MAX` (plank, hang) satırları:
- SAĞ/SOL: 1 cm değiştir. **BAS: o anki ölçümü kalibrasyon değeri yap** (en kolayı: kişiyi/kartonu pozisyona getirin, basın).
- Seri komutla: `S1 CAL 32 18`, `S2 CAL 12 45`.

| Egzersiz | Ölçüm | Kalibrasyon anlamı | Varsayılan |
|---|---|---|---|
| Şınav | Sensör yerde, göğüs altında, yukarı bakar | UST = kollar düz göğüs mesafesi, ALT = en alt | 32 / 18 cm (arkadaşın eşikleri) |
| Squat | Sensör yerde kalça altında yukarı (veya üstte aşağı bakan; sıra ters girilir) | UST = ayakta, ALT = çömelmiş | 80 / 50 cm |
| Plank | Sensör yerde göğüs altında | MIN–MAX = pozisyonda sayılan bant | 12–45 cm |
| Hangboard | Sensör gövdeye bakar (yanda/önde) | MIN–MAX = sporcu asılıyken bulunduğu bant | 5–40 cm |

Tam tekrar = aralığın en az %90'ı, yarım tekrar = %50–90. Tekrar ancak başlangıç konumuna (%10 içi) dönünce sayılır. 0.35 sn'den kısa veya 10 sn'den uzun hareket, 25 cm'den büyük tek örnekli sıçrama ve 0.6 sn'den uzun ölçüm kesintisi tekrar sayılmaz.

## 5. Wi-Fi (isteğe bağlı; USB her zaman yedek)
1. Telefon hotspot'u açın (2.4 GHz). PC ve ESP32 aynı hotspot'ta olsun.
2. PC'de güçlü bir token belirleyin ve sunucuyu LAN modunda başlatın:
   ```powershell
   $env:CLIMBTRACK_TOKEN = python -c "import secrets;print(secrets.token_urlsafe(16))"
   echo $env:CLIMBTRACK_TOKEN
   python app.py --lan
   ```
   Konsol, antrenör cihazları için `http://<PC-IP>:8000/login?token=...` ve ESP32 için `/api/ingest` adresini yazar.
3. `firmware/climbtrack_duo/wifi_config.h.example` → `wifi_config.h` kopyalayın, SSID/şifre/URL/token girin. `config.h`: `ENABLE_WIFI 1`. Yükleyin.
4. Wi-Fi'den gelen her şey `bench` olarak kaydedilir (gerçek sporcu verisi için: `python app.py --lan --ingest-source sensor`, yalnızca doğrulanmış gerçek ölçümde).
5. USB köprüsü ve Wi-Fi aynı anda açıksa tekrarlar SQLite'ta tek kayda iner (set: UNIQUE, örnek: istasyon+açılış+ms).

## 6. Antrenörün başka cihazdan izlemesi
- `python app.py --lan` (token en az 12 karakter). Antrenör telefonu/tableti aynı ağda `http://<PC-IP>:8000/login?token=<token>` açar → 12 saatlik HttpOnly çerez → panel **salt okunur** (kart kaydı, model eğitimi, etiketleme yalnızca PC'den).
- Bağlantı şifrelenmez (düz HTTP). Yalnızca kendi hotspot'unuzda kullanın, token'ı paylaştığınız kişiyle sınırlı tutun.
- Windows Güvenlik Duvarı ilk açılışta Python'a izin sorar: yalnızca "Özel ağ" seçin.

## 7. Paneli donanımsız denemek
Ayrı bir test veri tabanıyla sahte iki istasyon akışı (gerçek kayıtlarınıza karışmaz):
```powershell
$env:CLIMBTRACK_DB = "data/panel_test.sqlite"
python app.py --demo            # 1. terminal
python tests/panel_feed_sim.py  # 2. terminal (aynı CLIMBTRACK_DB)
```

## Dosyalar ne işe yarar
| Dosya | Görev |
|---|---|
| `firmware/climbtrack_duo/` | **Ana firmware.** `config.h` pinler/ayarlar, `ultrasonic.h` kesmeli sıralı ölçüm, `motion.h` tekrar/pozisyon analizi, `station.h` istasyon durum makinesi + JSON, `ui.h` OLED+joystick, `buzzer.h` bloklamayan ses, `rfid_reader.h`, `net.h` Wi-Fi görevi |
| `firmware/sensor_test/` | İki sensör kablolama testi |
| `firmware/arkadas_orijinal/` | Arkadaşın çalışan tek istasyonlu şınav kodu (değiştirilmedi, referans) |
| `firmware/climbtrack/` | Eski v1 firmware (eski pin planı; yalnızca testler için tutuldu) |
| `usb_bridge.py` | USB seri ↔ SQLite köprüsü, RFID kart cevabı |
| `ingest.py` | USB ve Wi-Fi'nin ortak mesaj işleyicisi |
| `app.py` | Yerel web sunucusu + API (canlı, geçmiş, karşılaştırma, replay, AI, LAN güvenliği) |
| `db.py` | SQLite şeması ve göçler (`users`, `sessions`, `sets`, `live_state`, `samples`, `set_labels`, `user_limits`) |
| `dashboard.html`, `static/` | Antrenör paneli, 3D figür (`figure.js`, Three.js yerel kopya) |
| `ai/model.py` | Random Forest başarı tahmini + sınırlar içinde hedef önerisi |
| `ai/motion_model.py` | 2. model: etiketli gerçek sensör setleriyle hareket örüntüsü sınıflandırma |
| `ai/generate_demo.py` | Sentetik veri (4 egzersiz, 1152 set) |
| `users.py` | Kart ↔ kullanıcı kayıt aracı |
| `tests/`, `run_tests.py` | Yazılım testleri |
| `PROTOKOL.md` | JSON mesaj protokolü ve komutlar |
