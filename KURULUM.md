# Kurulum rehberi (iki istasyonlu ClimbTrack)

Sıra önemli: **önce yazılımı ve donanımsız demoyu çalıştırın, sonra tek sensörle donanımı bağlayın, en son ikinci sensörü ekleyin.**

## 0. Gerekenler
- Windows/macOS/Linux bilgisayar, **Python 3.12** (test edilen: 3.12.10), Arduino IDE 2.x
- Python paketleri `requirements.txt` içinde. Test edilen sürümler: **scikit-learn 1.6.1**, pandas 3.1.2, numpy 2.5.5, pyserial 3.5+
- Arduino IDE → Kart Yöneticisi: **esp32 by Espressif** (Deneyap Kart tanımları bunun içinde; test edilen sürüm 3.0.7) ya da Deneyap'ın kendi kart paketi
- Kütüphane Yöneticisi: **Adafruit SSD1306**, **Adafruit GFX Library** (Adafruit BusIO ile birlikte gelir), **MFRC522** (GithubCommunity)

## 1. Python tarafı ve paneli başlatma
```powershell
cd ClimbingTrack
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1          # engellenirse komutları .venv\Scripts\python.exe ile çalıştırın
python -m pip install -r requirements.txt
python run_tests.py                 # tüm yazılım testleri (C++ testleri için g++ gerekir, yoksa atlanır)
python app.py --demo                # yerel demo: hesaplar, örnek geçmiş, başlangıç programları, AI modelleri
```
Tarayıcı: **http://127.0.0.1:8000**.

`--demo` ilk açılışta (yalnızca bir kez; yeniden başlatınca tekrar eklenmez, mevcut kayıtlar silinmez):
- Hesaplar: **User 1**, **User 2** (sporcu) ve **Coach** (antrenör), parola **123**. Bu parola yalnızca yerel demo içindir:
  sunucu `123` ile girişi yalnızca panel bilgisayarından (127.0.0.1) kabul eder; üretim/LAN güvenlik ayarı değildir.
- RFID kartları: 62685B51 → User 1 (U01), E0544558 → User 2 (U02) (kart başka birine kayıtlıysa dokunulmaz).
- User 1 (ileri seviye, düzenli gelişim) ve User 2 (başlangıç) için 8'er antrenmanlık **örnek geçmiş** (şınav, squat, plank, hangboard).
  Kaynağı `synthetic`tir; panelde “Örnek geçmiş” olarak gösterilir, cihaz ölçümleriyle tek istatistikte birleştirilmez.
- Her iki sporcu için örnek geçmişten hazırlanmış, onaylanmış başlangıç programı (ilk RFID girişinde cihaza iner).
- AI modelleri örnek (sentetik) verilerle eğitilir: **gerçek sporcu modeli değildir**, panelde öyle yazılır.

`--demo` olmadan (`python app.py`) örnek veri ve hesaplar eklenmez. Kart isimleri: `python users.py add 62685B51 U01 "Ayşe"`.

## 2. Panel
Antrenör (Coach) üç bölüm görür:

| Bölüm | İçerik |
|---|---|
| **Canlı Antrenman** | İki istasyonun bağlantı şeridi (USB/Wi-Fi, ölçüm/sn), istasyon başına 3D figür, hareket, SET x/y, tekrar/süre, hedef, dinlenme, mesafe grafiği ve o antrenmanda kaydedilen setler. RFID girişi olmayan istasyon **pasiftir**; figür yalnızca girişli, bağlı ve geçerli ölçüm veren istasyonda hareket eder. **İncele** bir istasyonu büyütür, diğeri akmaya devam eder |
| **Sporcular** | Sporcu kartları; her hareket için gelişim grafiği (en iyi set, hedef) ve antrenman geçmişi (set, hedef, sonuç, dinlenme, tekrar süresi, hareket aralığı, tutarlılık, kopma) |
| **Antrenman Programları** | Antrenman sonrası hazırlanan AI önerisi ve gerekçesi; set/hedef/dinlenme düzenlenir → **Onayla ve gönder** (veya Reddet). Gönderilen programın cihaza ulaşıp ulaşmadığı, önceki programlar |

Sporcu (User 1 / User 2) yalnızca kendi verisini görür: **Programım** (antrenörün gönderdiği program, cihazdaki açık oturum), **Antrenman Geçmişim**, **Gelişimim**. Bekleyen AI önerilerini göremez.

3D figür ultrasonik mesafeye dayalı temsili bir görselleştirmedir, gerçek 3D iskelet takibi değildir. Sürükleyerek kamerayı döndürebilir, çift tıklayarak sıfırlayabilirsiniz.

Model değerlendirme araçları (eski Model Lab: metrikler, confusion matrix, baseline) ana arayüzden kaldırıldı; kodu ve API'si (`/api/metrics`, `/api/dataset`, `/api/train`) ile testleri korunur.

## 3. Donanımsız demo (sanal cihaz)
`demo_cihaz.py`, ESP32 firmware'inin JSON mesajlarını üretip USB köprüsünün kullandığı yoldan geçirir: iki sporcu aynı anda set yapar,
çıkışta AI önerisi oluşur, koç onaylar, program bir sonraki girişte `PROG` ile sanal cihaza iner. **Simülasyondur, ölçüm değildir**;
bu yüzden yalnızca ayrı bir veri tabanına yazar (gerçek `data/climbtrack.sqlite` dosyasını reddeder):
```powershell
$env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"; python app.py --demo     # 1. terminal
$env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"; python demo_cihaz.py     # 2. terminal  (--onayla: koç onayını betik verir, --hizli: kısa dinlenme)
```
Ayrıntılı akış: [DEMO_SENARYOSU.md](DEMO_SENARYOSU.md).

## 4. Donanım: adım 1, tek sensör (mevcut devre)
1. Güç kesikken arkadaşın devresini `PIN_TABLOSU.md` ile karşılaştırın. **Echo hattında 1k/2k bölücü var mı?** Yoksa takın.
2. `firmware/sensor_test/sensor_test.ino` yükleyin. Serial Monitor 115200: `S1 23.4 cm  S2 NO_ECHO` (ikinci sensör takılı değilken normal). Kartonu 20, 40, 60 cm'ye koyup cetvelle karşılaştırın.
3. `firmware/climbtrack_duo/config.h` içinde `#define ENABLE_STATION2 0` yapın, `climbtrack_duo.ino` yükleyin (kart: Deneyap Kart / Deneyap Kart 1A).
4. Serial Monitor'de `{"type":"hello",...,"stations":1}` görmelisiniz. OLED: "KART OKUTUN".
5. Kartı okutun → OLED: `> HEDEF / CIKIS`. HEDEF → SINAV → `SW: SET 1 BASLAT`. Kartonla 3 şınav hareketi (32 cm üst, 18 cm alt): her tam tekrarda kısa bip, ekranda `3/10 TEKRAR`. Hedefe ulaşınca set **bitmez** (`HEDEF +n DEVAM!`); `SW: SETI BITIR` ile bitirin (set sesi, `SET 1/3 KAYDEDILDI`). Aynı kartı tekrar okutmak antrenmanı bitirir (set sürüyorsa önce onay sorulur). Kontroller: YUKARI/AŞAĞI satır, SW seç; iki sporcu açıkken SAĞ/SOL kullanıcı değiştirir (diğer istasyon durmaz).
6. Serial Monitor'ü **kapatın** (port tek programa açılır), köprüyü ayrı terminalde açın:
   ```powershell
   python usb_bridge.py --port COM3 --source bench --quiet
   ```
   COM numarası: Aygıt Yöneticisi → Bağlantı noktaları. Paneldeki **İstasyon 1** şeridi yeşile döner: `Bağlı · USB · masaüstü test · 0.2 sn önce`, sağda yaklaşık **14 ölçüm/sn** (tek sensör; iki sensörde istasyon başına ~12.5).

### Bağlantı şeridi ne anlatır
| Görünüm | Anlamı / yapılacak |
|---|---|
| Gri · "Veri gelmedi · ESP32 / köprü bağlı değil" | Bu istasyondan hiç mesaj gelmedi. Köprü çalışıyor mu, COM doğru mu, `ENABLE_STATION2` açık mı? |
| Yeşil · "Bağlı · USB/WIFI · … sn önce" | Son 2.5 sn içinde veri geldi; sağdaki sayı son 5 sn'deki ölçüm/sn |
| Sarı · "sensör yanıtı yok" | ESP32 bağlı ama son 1 sn'de geçerli yankı yok: kablo, 1k/2k bölücü, sensör yönü |
| Kırmızı · "USB köprüsü kapalı" / "Veri akışı kesildi" | Köprü kapatıldı veya veri durdu; 3D figür donar ve griye döner |

## 5. Donanım: adım 2, ikinci sensör
1. Güç kesikken ikinci HC-SR04: VCC→5V, GND→GND, TRIG→**D9** (GPIO2), ECHO→**1k/2k bölücü**→**D13** (GPIO12). Bu bağlantı ekibin fiziksel devresinde iki sensörle test edildi.
   - ⚠ D9 ve D13 ESP32 **açılış (strapping) pinleridir**. Arduino IDE yüklemede `Failed to connect` / `Wrong boot mode` derse, yükleme sırasında ikinci sensörün TRIG kablosunu çıkarın. Kart açılmıyorsa (`flash read err`, sürekli reset) ECHO hattındaki 2 kΩ'luk GND direncinin takılı olduğunu kontrol edin, 1A kartta SD kart yuvası boş olsun. Ayrıntı ve strapping olmayan yedek pinler (A4/A3): `PIN_TABLOSU.md`.
2. `sensor_test` ile iki sütunun da ölçtüğünü doğrulayın.
3. `config.h`: `ENABLE_STATION2 1`, yeniden yükleyin. `"stations":2`.
4. OLED'de joystick SAĞ/SOL = istasyon seçimi (seçili başlık ters renkli). **RFID kartı daima seçili istasyona atanır.** İkinci kartı okutmadan önce İstasyon 2'yi seçin.

Sensör pinleri: İstasyon 1 TRIG D0 / ECHO D1, İstasyon 2 TRIG D9 / ECHO D13 (`config.h` ve `sensor_test.ino`). RFID (SS=D4, RST=D12), OLED (I2C SDA=D10, SCL=D11), joystick (A0, A1, D14) ve buzzer (D15) yapılandırması değiştirilmedi; ayrıntı `PIN_TABLOSU.md`.

## 6. Kalibrasyon (her egzersiz ve her istasyon için ayrı)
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

## 7. Wi-Fi (isteğe bağlı; USB her zaman yedek)
1. Telefon hotspot'u açın (2.4 GHz). PC ve ESP32 aynı hotspot'ta olsun.
2. PC'de güçlü bir token belirleyin ve sunucuyu LAN modunda başlatın:
   ```powershell
   $env:CLIMBTRACK_TOKEN = python -c "import secrets;print(secrets.token_urlsafe(16))"
   echo $env:CLIMBTRACK_TOKEN
   python app.py --demo --lan
   ```
   Konsol, antrenör cihazları için `http://<PC-IP>:8000/login?token=...` ve ESP32 için `/api/ingest` adresini yazar.
3. `firmware/climbtrack_duo/wifi_config.h.example` → `wifi_config.h` kopyalayın, SSID/şifre/URL/token girin. `config.h`: `ENABLE_WIFI 1`. Yükleyin.
4. Wi-Fi'den gelen her şey `bench` olarak kaydedilir (gerçek sporcu verisi için: `python app.py --lan --ingest-source sensor`, yalnızca doğrulanmış gerçek ölçümde). Şeritte kanal **WIFI** görünür.
5. USB köprüsü ve Wi-Fi aynı anda açıksa tekrarlar SQLite'ta tek kayda iner (set: UNIQUE, örnek: istasyon+açılış+ms).

Uyumluluk kontrolü (kod incelemesi, donanımda denenmedi): firmware set mesajı ≤1800 bayt (= Wi-Fi mesaj sınırı), tekrar listesi ≤40 (sunucu sınırı 60), Wi-Fi paketi ≤20 mesaj (sunucu sınırı 40) ve ≤~25 KB (sunucu sınırı 64 KB). USB ve Wi-Fi aynı `ingest.py` işleyicisini kullanır.

## 8. Antrenörün başka cihazdan izlemesi
- `python app.py --lan` (token en az 12 karakter). Antrenör telefonu/tableti aynı ağda `http://<PC-IP>:8000/login?token=<token>` açar → 12 saatlik HttpOnly çerez → panel **salt okunur** (kart kaydı, model eğitimi, etiketleme yalnızca PC'den; bu düğmeler uzaktan gizlenir).
- Bağlantı şifrelenmez (düz HTTP). Yalnızca kendi hotspot'unuzda kullanın.
- Windows Güvenlik Duvarı ilk açılışta Python'a izin sorar: yalnızca "Özel ağ" seçin.

## 9. Yapay zekâ: veri ayrımı ve yeterlilik
- **Demo modeli** yalnızca `synthetic`, **gerçek veri modeli** yalnızca `sensor` + `manual` ile eğitilir. `bench` (masaüstü test) başarı modeline hiç girmez.
- Her egzersiz için en az **20 kullanılabilir set** (sporcunun ilk seti hariç), **4 sporcu** ve hem başarılı hem başarısız set gerekir. Yeterlilik `/api/dataset` ile görülür. Yeterli gerçek veri yokken antrenman önerisi kural tabanlı hesaplanır ve gerekçesinde böyle yazılır.
- Yeterli veri yoksa model **eğitilmez ve sonuç üretmez**. Yeniden eğitimde, eğitilemeyen egzersizin eski model dosyası silinir (eski model yanıt veremez).
- Random Forest ayarları korunmuştur: 200 ağaç, derinlik ≤5, yaprakta ≥3 örnek, random_state 42; sporcuya göre ayrık %30 test; baseline DummyClassifier (prior).

## 10. Paneli sahte istasyon akışıyla denemek (geliştirici testi)
Bölüm 3'teki sanal cihaz çoğu durum için yeterlidir. Yalnızca sürekli mesafe akışı gerekiyorsa ayrı bir test veri tabanıyla sahte iki istasyon akışı (gerçek kayıtlarınıza karışmaz):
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
| `blynk_bridge.py` | İsteğe bağlı Blynk Cloud aktarımı (`python app.py --blynk`, varsayılan kapalı): `BLYNK_KURULUM.md` |
| `usb_bridge.py` | USB seri ↔ SQLite köprüsü, RFID kart cevabı |
| `ingest.py` | USB ve Wi-Fi'nin ortak mesaj işleyicisi |
| `app.py` | Yerel web sunucusu + API (canlı, geçmiş, karşılaştırma, replay, AI, veri seti, koç analizi, LAN güvenliği) |
| `db.py` | SQLite şeması ve göçler (`users`, `sessions`, `sets`, `live_state`, `samples`, `set_labels`, `user_limits`) |
| `dashboard.html` | Panel: antrenör (Canlı Antrenman, Sporcular, Antrenman Programları) ve sporcu (Programım, Geçmişim, Gelişimim) |
| `static/dashboard.js`, `static/dashboard.css` | Panel mantığı ve koyu tema |
| `static/figure.js` | Anatomik 3D sporcu (eklem çözümlü poz, egzersize göre kamera, sürükle-döndür); Three.js yerel kopya |
| `ai/model.py` | Random Forest başarı tahmini + sınırlar içinde hedef önerisi + veri yeterliliği |
| `ai/motion_model.py` | 2. model: etiketli gerçek sensör setleriyle hareket örüntüsü sınıflandırma |
| `ai/generate_demo.py` | Sentetik veri (4 egzersiz, 1152 set) |
| `users.py` | Kart ↔ kullanıcı kayıt aracı |
| `demo_seed.py` | Yerel demo kurulumu (bir kez): hesaplar, kartlar, örnek geçmiş, başlangıç programları |
| `athletes.py` | Panel için okunur sporcu özetleri (antrenmanlar, gelişim; örnek geçmiş ve cihaz ölçümü ayrı) |
| `planner.py` | Antrenman programları: antrenman sonrası AI önerisi, antrenör onayı, `PROG` ile cihaza teslim (ve önceki OFFER/APPLY akışı) |
| `demo_cihaz.py` | Donanımsız demo: sanal iki istasyonlu ESP32 (ayrı veri tabanına yazar) |
| `tests/`, `run_tests.py` | Yazılım testleri (`test_workflow.py`: demo kurulumu, iki sporcu, çıkış → öneri → onay → PROG; `test_ui_api.py`: panel yapısı, eğitilmemiş model koruması) |
| `PROTOKOL.md` | JSON mesaj protokolü ve komutlar |
