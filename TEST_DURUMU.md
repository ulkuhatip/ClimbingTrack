# Test durumu: ne doğrulandı, ne doğrulanmadı

Tarih: 21.12.2026 (panel yenilemesi sonrası güncellendi). **Bu paketin hiçbir parçası henüz gerçek Deneyap Kart'a yüklenip denenmedi.** Aşağıdaki "doğrulandı" satırları yazılım testleri ve derleme kontrolleridir.

## Son çalıştırma (21.12.2026, Windows 11, Python 3.12.10, scikit-learn 1.6.1, pandas 3.1.2, numpy 2.5.5)
- `python run_tests.py`: **5/5 Python testi geçti** (test_app, test_rest, test_rfid, test_duo, test_ui_api).
- **C++ firmware testleri bu makinede ÇALIŞTIRILMADI** (g++ yok, otomatik atlandı). Firmware bu güncellemede değiştirilmedi; C++ sonuçları önceki çalıştırmaya aittir. `test_duo` önceden kaydedilmiş firmware simülasyon çıktısını (`tests/fixtures/duo_sim_output.jsonl`) kullandı.
- Firmware bu güncellemede **arduino-cli ile yeniden derlenmedi** (değişiklik yok).
- Düzeltilen hata: SQLite bağlantıları `with` bloğunda kapanmıyordu; Windows'ta veri tabanı dosyası kilitli kalıyor ve testler geçici klasörü silerken başarısız oluyordu. `db.connect()` artık bağlantıyı kapatıyor.

## 22.12.2026: kişisel program, roller, ESP32 hedef protokolü
Aşağıdakiler yazılım testidir (Linux, Python 3.13, g++). **Gerçek ESP32, OLED, joystick, USB veya Wi-Fi ile hiçbir şey denenmedi.**

| Kontrol | Nasıl | Sonuç |
|---|---|---|
| Kapasite regresyonu | `tests/test_planner.py` | sporcu bazlı ayrım, sızıntı yok, sentetik veride baseline'lardan iyi (sayılar: `SENTETIK_VERI.md`), az gerçek veride model kurulmuyor |
| Planlama ve onay | `tests/test_planner.py` | sınır dışına çıkmıyor, onaysız hedef geçerli olmuyor, kaçan hedefte yeniden hesap, red eski hedefi koruyor |
| Veri ayrımı | `tests/test_planner.py` | sentetik, bench ve gerçek veri karışınca eğitim reddediliyor |
| Veri tabanı güncellemesi | `tests/test_planner.py` + gerçek `climbtrack.sqlite` dosyasının kopyası | önce yedek alınıyor, eski set ve sporcu kayıtları aynı |
| Giriş ve yetki | `tests/test_auth.py` | bütün API adresleri girişsiz ve sporcu hesabıyla denendi; sporcu yalnızca kendi verisini alıyor; antrenör sporcu adına onaylayamıyor |
| ESP32 protokolü | `tests/test_plan_link.py`: gerçek firmware kaynağı + taklit Arduino ↔ gerçek `ingest.py`/`planner.py` | kabul, red, kayıp mesaj, set sürerken gelen hedef, sporcu değişimi, yeniden başlatma, yanlış kimlik |
| `KOMUT_PROTOKOLU.md` örnek arayüz kodu | geçici kopyada taklit Arduino ile | derlendi, kabul/red çalıştı; gerçek ekranda görülmedi |
| Paneller | Headless Chrome, 1400 px ve 420 px | antrenör programı oluşturdu, sporcu onayladı; geçmiş ve replay göründü |
| ESP32 derlemesi | arduino-cli 1.1.1, esp32 3.0.7; SSD1306 2.5.18, GFX 2.0.1, MFRC522 1.4.12 | `deneyapkart1A`: derlendi (%30 flash, %8 RAM). `deneyapkart`, örnek arayüz koduyla: derlendi (%29 flash). Wi-Fi açık sürüm bu kez derlenmedi. **Karta yüklenmedi** |

**Donanımda denenecekler:** `KOMUT_PROTOKOLU.md` bölüm 7. Ayrıca Wi-Fi'de komut cevabının cihaza ulaşması ve USB'de veri kaybı.

## Doğrulandı (bilgisayarda)
| Kontrol | Nasıl | Sonuç |
|---|---|---|
| Firmware ESP32 için derleniyor | arduino-cli, esp32 çekirdeği 3.0.7, kart `deneyapkart` ve `deneyapkart1A`; Adafruit SSD1306 2.5.18, GFX 2.0.1, MFRC522 1.4.12 | 2 istasyon: %29 flash, %8 RAM. Tek istasyon (`ENABLE_STATION2 0`): derlendi. Wi-Fi açık: %86 flash, derlendi. `sensor_test` ve arkadaşın orijinal kodu: derlendi |
| Hareket analizi | `tests/motion_test.cpp` | tam/yarım tekrar, ters kalibrasyon (sensör üstte), parazit, yankı yok, kesinti, çok hızlı hareket, tutarlılık, plank/hang süreleri, kopma sayısı |
| İki istasyonlu firmware simülasyonu | `tests/duo_sim.cpp`: gerçek `climbtrack_duo.ino`, taklit Arduino + taklit kesmeli iki HC-SR04 + taklit joystick/RFID | kart atama, aynı sporcu iki istasyonda olamaz, eş zamanlı şınav + plank, menü açıkken diğer istasyon saymaya devam ediyor, geçersiz ölçüm sayılmıyor, doğru istasyon/kullanıcıya set JSON, ölçülen dinlenme, sensör kopması → geçersiz set, iki sensör hiç aynı yuvada tetiklenmedi |
| Uçtan uca yazılım zinciri | `tests/test_duo.py`: firmware simülasyonunun JSON çıktısı → gerçek `usb_bridge.py` → SQLite → API | iki istasyonun setleri, canlı satırları ve örnekleri karışmıyor; replay doğru istasyonun mesafelerini veriyor; Wi-Fi batch + USB tekrarı tek kayıt; giriş ve yalnızca PC işlemleri |
| AI | `tests/test_app.py`, `test_duo.py` | 4 egzersiz için ayrı RF, kullanıcıya göre ayrık test, baseline, confusion matrix; öneri sınır dışına çıkmıyor; hareket modeli az veriyle eğitmeyi reddediyor |
| Eski sürüm uyumu | `test_rest.py`, `test_rfid.py`, eski firmware testleri | eski veri tabanı göçü, eski tek istasyon mesajları ve RFID cevapları çalışıyor |
| Panel (önceki sürüm) | Headless Chrome + sahte iki istasyon akışı (`tests/panel_feed_sim.py`) | iki 3D model ölçüme göre hareket ediyor, sparkline, replay, karşılaştırma, metrikler; konsol hatası yok |
| Yeni dört sayfalı panel | Headless Chrome (SwiftShader) ekran görüntüleri, 1440 px ve 640 px genişlik | Live Training (demo: şınav, squat, plank, hangboard; tekrar/yarım tekrar sayımı, plank kopması), Athletes, AI Coach (tahmin + öneri + açıklama), Model Lab; JavaScript konsol hatası yok. **Gerçek istasyon verisiyle yeni panel görsel olarak denenmedi** (yalnızca API testleriyle) |
| Panel API'si ve AI kuralları | `tests/test_ui_api.py` | eğitilmemiş model tahmin/öneri üretmiyor; yeniden eğitimde eski model dosyası siliniyor; gerçek veri yetersizliği egzersiz başına raporlanıyor; bench gerçek veriye sayılmıyor; `/api/dataset`, `/api/coach`, canlı ölçüm/sn; demo.js sunucuya istek atmıyor |

Tümünü çalıştırmak: `python run_tests.py` (g++ olan makinede 6 C++ + 8 Python testi).

Sentetik model sonuçları (test kullanıcıları eğitimde yok, baseline balanced accuracy %50): şınav %60, squat %73, plank %64, hangboard %68 balanced accuracy. **Sentetik veridir, gerçek performans kanıtı değildir.**

## Gerçek donanımda test EDİLMEDİ
| Özellik | Risk / ne denenmeli |
|---|---|
| Kesmeli (interrupt) Echo ölçümü | Simülasyonda doğru. Gerçekte `sensor_test` ile karşılaştırın; değerler aynı olmalı |
| İkinci HC-SR04 (D9/D13) | **Ekip bildirdi:** fiziksel devrede iki HC-SR04 test edildi ve çalışıyor (21.12.2026). Bu oturumda donanım denemesi yapılmadı. Ana firmware'in (`climbtrack_duo`, kesmeli ölçüm) bu pinlerle gerçek kartta çalıştığı, ekibin hangi sketch ile test ettiğine bağlıdır: `sensor_test` ve `climbtrack_duo` ikisiyle de doğrulayın. Girişim: sensörler birbirine bakarsa yanlış mesafe olabilir |
| D9 (GPIO2) / D13 (GPIO12) açılış pinleri | Soğuk açılış, reset düğmesi, Arduino IDE ile yükleme ve ECHO bölücüsü takılıyken birkaç kez denenmeli. Riskler ve yedek pinler: `PIN_TABLOSU.md` |
| Echo gerilim bölücü | Arkadaşın devresinde var mı bilinmiyor: **ölçün** |
| Adafruit OLED çizimi | Ekran düzeni bilgisayarda metin olarak test edildi. Gerçek ekranda taşma / okunabilirlik denenmeli |
| Joystick yönleri | Modül dönükse `joystick.h` içinde `JOY_SWAP_XY` / `JOY_INVERT_*` |
| Aktif buzzer desenleri | Arkadaşın kodu aktif buzzer gibi kullanıyor; pasifse `BUZZER_PASSIVE 1` |
| RFID + RGB LED (1A, GPIO13) | Kısa LED titremesi beklenir |
| Wi-Fi görevi (FreeRTOS, çekirdek 0) | Derlendi, hiç çalıştırılmadı. Okul ağı cihazları ayırıyorsa (client isolation) telefon hotspot'u kullanın |
| Gerçek sporcuyla şınav/squat/plank/hangboard | Hiç denenmedi. Varsayılan kalibrasyonlar tahmindir |
| Panelin telefonda görünümü | Yalnızca masaüstü Chrome'da (640 px'e kadar daraltılarak) denendi; gerçek telefon/tablette denenmedi |
| Yeni panelin gerçek ESP32 akışıyla görünümü | Bağlantı şeridi (USB/Wi-Fi, ölçüm/sn), 3D figürün gerçek ölçümle hareketi ve son set satırı yalnızca API testleriyle doğrulandı |
| 3D figür performansı | Üç WebGL görünümü (2 canlı + replay) gölgeli çiziliyor; zayıf bilgisayarda/telefonda kare hızı denenmedi |
| Uzun süreli çalışma | Saatlerce akış, SQLite büyümesi denenmedi (set dışı örnekler 10 dk sonra silinir) |

## Bilinen sınırlamalar (tasarım gereği)
- Tek ultrasonik sensör yalnızca en yakın yüzeye mesafeyi ölçer. Eklem açısı, vücut formu, kalça düşmesi, hangboard yükü **ölçülmez**.
- Hangboard modu bir **pozisyon vekil ölçümüdür**: sporcunun bir mesafe bandında bulunması asılı olduğunu kanıtlamaz.
- 3D model iskelet takibi değildir: egzersize göre seçilen hazır bir pozun, ölçülen mesafe ve kalibrasyonla hesaplanan tek bir orana göre çizimidir.
- AI skoru kalibre olasılık veya antrenman reçetesi değildir. Hedef önerisi yalnızca kullanıcının girdiği sınırlar içindedir.
- LAN erişimi düz HTTP'dir (şifrelenmez); yalnızca güvenilir hotspot'ta kullanın.
