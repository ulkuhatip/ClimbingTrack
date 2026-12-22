# Kurulum rehberi (iki istasyonlu ClimbTrack)

Sıra önemli: **önce yazılımı ve demo modunu çalıştırın, sonra tek sensörle donanımı bağlayın, en son ikinci sensörü ekleyin.**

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
python users.py seed-team           # arkadaşın iki kartı: 62685B51 -> U01, E0544558 -> U02 (isimleri sonra değiştirin)
python run_tests.py                 # tüm yazılım testleri (C++ testleri için g++ gerekir, yoksa atlanır)
python accounts.py setup --demo-athlete P00   # bir kez: giriş hesapları (parolaları not alın)
python app.py --demo                # sentetik veriyi yükler, DEMO modellerini eğitir (yaklaşık 15-30 sn), paneli açar
```
Tarayıcı: **http://127.0.0.1:8000**. Kart isimleri: `python users.py add 62685B51 U01 "Ayşe"`.

> `seed-team` adımını atlamayın: firmware'deki yedek kart listesi (`config.h` → `KNOWN_CARDS`) kartı PC bağlı olmasa da tanır, ama SQLite'ta kayıtlı olmayan kartla gelen set **güvenlik gereği kaydedilmez** ("Unknown RFID card").

`--demo` olmadan da başlatılabilir (`python app.py`); o zaman sentetik veri yüklenmez ve model eğitilmez. Eğitilmemiş bir model **hiçbir tahmin/öneri üretmez**.

## 2. Antrenör paneli: beş sayfa
Soldaki menüden (telefonda üstteki menüden):

| Sayfa | İçerik |
|---|---|
| **Live Training** | İstasyon bağlantı şeridi (USB/Wi-Fi, ölçüm/sn, son veri), iki istasyonun 3D figürü, egzersiz, tekrar, süre, hedef ilerlemesi, dinlenme, son 20 sn mesafe grafiği, demo modu |
| **Athletes** | Sporcu profilleri (kartlar), profil özeti, gelişim grafiği, iki sporcu karşılaştırması, antrenman replay + hareket etiketi, kayıt tablosu, RFID kart kaydı |
| **AI Coach** | Kişisel performans analizi, sonraki set başarı tahmini (gösterge), sınırlar içinde hedef önerisi, **"Bu sonuç neye dayanıyor?"** açıklaması (girdiler, değerleri ve model önemleri) |
| **Training Plans** | Program oluşturma, onay durumu, hedef değişiklikleri, cihaza aktarım |
| **Model Lab** | Kapasite regresyonu (MAE, RMSE, baseline), veri setleri (kaynak başına ayrı), gerçek veri yeterliliği, Random Forest parametreleri, eğitim/test ayrımı, accuracy, balanced accuracy, F1, Brier, confusion matrix, baseline farkı, girdi önemleri, 2. model, ölçüm sınırları |

3D görünümde **sürükleyerek** kamerayı döndürebilir, **çift tıklayarak** varsayılan açıya dönebilirsiniz. Her egzersizin kendi kamera açısı vardır.

## 3. Demo modu (donanım yokken)
1. `python app.py --demo` ile paneli açın, **Live Training** sayfasında **"Demo modunu başlat"** düğmesine basın.
2. İki sanal sporcu (Sanal Sporcu A / B) iki istasyon panelinde hareket eder. Her biri için açılır listeden **Şınav, Squat, Plank, Hangboard** seçin.
3. **Duraklat / Devam et** animasyonu dondurur; **Demoyu kapat** gerçek istasyon görünümüne döner.
4. Sunum için doğrudan açma: `http://127.0.0.1:8000/?demo=1&a=squat&b=hang` (`a`, `b`: pushup, squat, plank, hang).

Demo verisinin ayrı tutulması:
- Sanal sporcular **tarayıcıda** üretilir; sunucuya hiçbir şey gönderilmez, SQLite'a yazılmaz, AI eğitimine girmez.
- Panel demo sırasında sarı çizgili **SİMÜLASYON** etiketi, sarı çerçeve ve "kaydedilmez" notu gösterir.
- Üstteki bağlantı şeridi demo sırasında da **gerçek** istasyonların durumunu gösterir (simülasyon "bağlı" görünmez).
- Simülasyon, firmware'in varsayılan kalibrasyonlarını (şınav 32/18, squat 80/50, plank 12–45, hang 5–40 cm) ve aynı sayma kurallarını kullanır; yaklaşık %12 yarım tekrar ve plank/hang'de ara sıra kopma üretir. Set hedefe ulaşınca 15 sn dinlenme ve yeni set başlar.

## 4. Donanım: adım 1, tek sensör (mevcut devre)
1. Güç kesikken arkadaşın devresini `PIN_TABLOSU.md` ile karşılaştırın. **Echo hattında 1k/2k bölücü var mı?** Yoksa takın.
2. `firmware/sensor_test/sensor_test.ino` yükleyin. Serial Monitor 115200: `S1 23.4 cm  S2 NO_ECHO` (ikinci sensör takılı değilken normal). Kartonu 20, 40, 60 cm'ye koyup cetvelle karşılaştırın.
3. `firmware/climbtrack_duo/config.h` içinde `#define ENABLE_STATION2 0` yapın, `climbtrack_duo.ino` yükleyin (kart: Deneyap Kart / Deneyap Kart 1A).
4. Serial Monitor'de `{"type":"hello",...,"stations":1}` görmelisiniz. OLED: sol yarı İstasyon 1, sağda "2.sensor kapali".
5. Kartı okutun → OLED'de "IST1: User 1". Joystick bas → menü → `[ SET BASLAT ]` → bas. Kartonla 3 şınav hareketi (32 cm üst, 18 cm alt), tekrar bip, sonra menüden `[ SET BITIR ]`.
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
   Konsol, telefon/tablet için `http://<PC-IP>:8000/login` ve ESP32 için `/api/ingest` adresini yazar.
3. `firmware/climbtrack_duo/wifi_config.h.example` → `wifi_config.h` kopyalayın, SSID/şifre/URL/token girin. `config.h`: `ENABLE_WIFI 1`. Yükleyin.
4. Wi-Fi'den gelen her şey `bench` olarak kaydedilir (gerçek sporcu verisi için: `python app.py --lan --ingest-source sensor`, yalnızca doğrulanmış gerçek ölçümde). Şeritte kanal **WIFI** görünür.
5. USB köprüsü ve Wi-Fi aynı anda açıksa tekrarlar SQLite'ta tek kayda iner (set: UNIQUE, örnek: istasyon+açılış+ms).

Uyumluluk kontrolü (kod incelemesi, donanımda denenmedi): firmware set mesajı ≤1800 bayt (= Wi-Fi mesaj sınırı), tekrar listesi ≤40 (sunucu sınırı 60), Wi-Fi paketi ≤20 mesaj (sunucu sınırı 40) ve ≤~25 KB (sunucu sınırı 64 KB). USB ve Wi-Fi aynı `ingest.py` işleyicisini kullanır.

## 8. Giriş hesapları ve başka cihazdan izleme
- Bir kez çalıştırın: `python accounts.py setup --demo-athlete P00`. Antrenör (`antrenor`), kayıtlı her sporcu (`u01`, `u02`) ve sentetik sporcu (`p00`) için rastgele parola üretip **bir kez** gösterir.
- Kendi parolanızı belirlemek veya parola yenilemek: `python accounts.py add-coach hoca`, `python accounts.py add-athlete ayse U01`. Liste: `python accounts.py list`. Aynı işlemler panelde Athletes → Giriş hesapları bölümünde de var.
- Giriş, panel bilgisayarında da gereklidir. Oturum 12 saat sürer. Beş yanlış paroladan sonra o kullanıcı adı 30 sn kilitlenir.
- Telefon/tablet: `python app.py --demo --lan` (token gerekir), aynı ağda `http://<PC-IP>:8000/login`. Kart kaydı, model eğitimi, etiketleme ve hesap yönetimi yalnızca panel bilgisayarından yapılır.
- `CLIMBTRACK_TOKEN` artık yalnızca ESP32'nin veri göndermesi içindir; panel açmaz.
- Bağlantı şifrelenmez (düz HTTP): **parolalar ağda açık gider**. Yalnızca kendi hotspot'unuzda kullanın, başka yerde kullandığınız bir parolayı yazmayın.
- Windows Güvenlik Duvarı ilk açılışta Python'a izin sorar: yalnızca "Özel ağ" seçin.

### Antrenman programı akışı
1. Antrenör: Training Plans → geçmiş verisi, sporcu, istasyon ve sınırlar → **Program oluştur ve onaya gönder**. Sporcu kendi panelinden de isteyebilir.
2. Sporcu: Programım → **Kabul et / Reddet** (veya OLED arayüzü hazır olunca joystick ile).
3. Kabul edilen hedef, sporcu o istasyondayken cihaza gider. Set bitince sonuç programa işlenir; hedef tutmadıysa yeni öneri çıkar.

AI modelinin plan üretmesini göstermek için geçmiş verisi olarak **Sentetik demo**, sporcu olarak P00 seçin ve `p00` ile girin. U01/U02 için gerçek veri yetersiz olduğundan plan kural tabanlıdır ve öyle etiketlenir.

### Veri tabanı güncellemesi
Yeni sürüm ilk açılışta mevcut `data/climbtrack.sqlite` dosyasını önce `climbtrack.yedek-<tarih>.sqlite` adıyla kopyalar, sonra yeni tabloları ekler: `programs`, `program_items`, `target_offers`, `target_changes`, `approvals`, `plan_limits`, `accounts`, `web_sessions`. Eski tablolar ve kayıtlar değişmez.

## 9. Yapay zekâ: veri ayrımı ve yeterlilik
- **Demo modeli** yalnızca `synthetic`, **gerçek veri modeli** yalnızca `sensor` + `manual` ile eğitilir. `bench` (masaüstü test) başarı modeline hiç girmez; demo modu verisi sunucuya hiç gelmez.
- Her egzersiz için en az **20 kullanılabilir set** (sporcunun ilk seti hariç), **4 sporcu** ve hem başarılı hem başarısız set gerekir. Model Lab → "Gerçek veri yeterliliği" eksik olanı gösterir; AI Coach gerçek modda yetersizliği kırmızı uyarıyla belirtir.
- Yeterli veri yoksa model **eğitilmez ve sonuç üretmez**. Yeniden eğitimde, eğitilemeyen egzersizin eski model dosyası silinir (eski model yanıt veremez).
- Random Forest ayarları korunmuştur: 200 ağaç, derinlik ≤5, yaprakta ≥3 örnek, random_state 42; sporcuya göre ayrık %30 test; baseline DummyClassifier (prior).

## 10. Paneli sahte istasyon akışıyla denemek (geliştirici testi)
Demo modu (bölüm 3) çoğu durum için yeterlidir. Sunucu → panel zincirini de denemek isterseniz, ayrı bir test veri tabanıyla sahte iki istasyon akışı (gerçek kayıtlarınıza karışmaz):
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
| `firmware/climbtrack_duo/plan_link.h` | Hedef önerisi mesajları ve OLED/joystick tarafının çağıracağı fonksiyonlar |
| `usb_bridge.py` | USB seri ↔ SQLite köprüsü, RFID kart cevabı |
| `ingest.py` | USB ve Wi-Fi'nin ortak mesaj işleyicisi |
| `app.py` | Yerel web sunucusu + API (canlı, geçmiş, karşılaştırma, replay, AI, veri seti, koç analizi, LAN güvenliği) |
| `auth.py`, `accounts.py` | Giriş, oturum, roller; komut satırından hesap yönetimi |
| `planner.py` | Program oluşturma, onay, set sonrası yeniden hesap, cihaza hedef gönderme |
| `db.py` | SQLite şeması ve göçler (`users`, `sessions`, `sets`, `live_state`, `samples`, `set_labels`, `user_limits`, program/onay/hesap tabloları) |
| `dashboard.html` | Antrenör paneli (Live Training, Athletes, AI Coach, Training Plans, Model Lab) |
| `athlete.html`, `static/athlete.js` | Sporcu paneli |
| `login.html`, `static/login.js`, `static/login.css` | Giriş sayfası |
| `static/plans.js` | Antrenör panelinde programlar, kapasite metrikleri, hesaplar |
| `static/dashboard.js`, `static/dashboard.css` | Panel mantığı ve koyu tema |
| `static/figure.js` | Anatomik 3D sporcu (eklem çözümlü poz, egzersize göre kamera, sürükle-döndür); Three.js yerel kopya |
| `static/demo.js` | Demo modu: iki sanal sporcu, yalnızca tarayıcıda |
| `ai/model.py` | Random Forest başarı tahmini + sınırlar içinde hedef önerisi + veri yeterliliği |
| `ai/capacity_model.py` | Random Forest Regressor: tahmini kapasite |
| `ai/generate_plan_demo.py` | Hareket özellikli sentetik plan verisi (`SENTETIK_VERI.md`) |
| `ai/motion_model.py` | 2. model: etiketli gerçek sensör setleriyle hareket örüntüsü sınıflandırma |
| `ai/generate_demo.py` | Sentetik veri (4 egzersiz, 1152 set) |
| `users.py` | Kart ↔ kullanıcı kayıt aracı |
| `tests/`, `run_tests.py` | Yazılım testleri (`test_ui_api.py`: panel API'si, eğitilmemiş model koruması, demo ayrımı) |
| `PROTOKOL.md` | JSON mesaj protokolü ve komutlar |
| `KOMUT_PROTOKOLU.md` | Hedef önerisi protokolü ve arayüz entegrasyonu |
