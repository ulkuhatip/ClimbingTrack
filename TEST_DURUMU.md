# Test durumu: ne doğrulandı, ne doğrulanmadı

Tarih: 23.12.2026 (antrenör/sporcu paneli, RFID oturumu, AI öneri → antrenör onayı → PROG akışı). **Bu sürüm gerçek Deneyap Kart'a yüklenip denenmedi.** Aşağıdaki “doğrulandı” satırları yazılım testleri, derleme kontrolleri ve simülasyondur.

## Son çalıştırma (23.12.2026, Windows 11, Python 3.12)
- `python run_tests.py`: **ALL PASSED**: test_app, test_rest, test_rfid, test_duo, test_ui_api, test_roles, test_blynk, test_planner, **test_workflow (yeni)**; test_plan_link g++ olmadığı için SKIP.
- **C++ firmware simülasyonları bu makinede ÇALIŞTIRILMADI**: g++ yok, ve derlenen test programlarını Windows Uygulama Denetimi engelliyor.
  `tests/duo_sim.cpp` (yeni akışa göre yeniden yazıldı), `plan_sim.cpp`, `motion_test.cpp` ve tek istasyon / OLED'siz / buzzer'sız yapılandırma
  zig (clang) ile `-std=c++17 -Wall -Wextra` **yalnızca derlendi**: hata ve uyarı yok. `test_duo` kayıtlı simülasyon çıktısını
  (`tests/fixtures/duo_sim_output.jsonl`) kullandı; g++ olan makinede `python run_tests.py` yeni simülasyonu derleyip çalıştırır.
- Firmware bu sürümde **arduino-cli ile ESP32 için derlenmedi** (`net.h` ESP32'ye özel bölümü bilgisayarda derlenemez). Yüklemeden önce Arduino IDE'de derleyin.
- Panel JavaScript'i QuickJS ile sözdizimi denetimi ve sahte DOM üzerinde gerçek API yanıtlarıyla çalıştırıldı (antrenör 3 + sporcu 3 sayfa, hata yok). **Gerçek tarayıcıda görsel olarak denenmedi.**
- Donanımsız uçtan uca: `demo_cihaz.py --onayla --hizli` ayrı veri tabanında çalıştı: iki sporcu paralel, hedef aşıldı, çıkışta kayıt + AI önerisi, onay, yeniden girişte PROG teslimi.

## Yeni akış: neyin testi var
| Kontrol | Nasıl | Sonuç |
|---|---|---|
| Demo kurulumu | `tests/test_workflow.py` | User 1 / User 2 / Coach (123), kartlar, örnek geçmiş yalnızca ilk açılışta; tekrar açılışta çift kayıt yok, mevcut kayıt silinmiyor; `123` LAN'dan reddediliyor |
| İki sporcu bağımsız | `test_workflow.py`, `demo_cihaz.py` | iki istasyonun setleri, oturumları ve canlı durumu karışmıyor; bir sporcunun çıkışı diğerini etkilemiyor |
| RFID çıkışı | `test_workflow.py` | logout olayı → istasyon boşalıyor, antrenman `sessions.ended_at` ile kapanıyor, setler o sporcunun antrenmanı olarak kayıtlı |
| AI önerisi | `test_workflow.py` | çıkışta öneri (antrenör onayı bekler); tutulan hedef sınırlar içinde artıyor, zorlanılan korunuyor/azalıyor; düşük tutarlılık/çok kopmada artış yok; örnek ve cihaz verisi karışmıyor |
| Antrenör programı cihaza | `test_workflow.py` (HTTP + ingest) | antrenör düzenleyip onaylıyor; sporcu öneriyi göremiyor/onaylayamıyor (403); sonraki RFID girişinde `PROG` gidiyor, cihaz program kimliğini bildirene kadar tekrar, sonra `delivered_at`; eski firmware PROG almıyor |
| Panel yapısı | `test_ui_api.py` | antrenör/sporcu bölümleri var; Model Lab, tarayıcı demo modu ve teknik kaynak seçici yok; “gerçek 3D iskelet takibi değil” notu duruyor |

## Doğrulandı (bilgisayarda)
| Kontrol | Nasıl | Sonuç |
|---|---|---|
| Firmware ESP32 için derleniyor | arduino-cli, esp32 çekirdeği 3.0.7, kart `deneyapkart` ve `deneyapkart1A`; Adafruit SSD1306 2.5.18, GFX 2.0.1, MFRC522 1.4.12 | 2 istasyon: %29 flash, %8 RAM. Tek istasyon (`ENABLE_STATION2 0`): derlendi. Wi-Fi açık: %86 flash, derlendi. `sensor_test` ve arkadaşın orijinal kodu: derlendi |
| Hareket analizi | `tests/motion_test.cpp` | tam/yarım tekrar, ters kalibrasyon (sensör üstte), parazit, yankı yok, kesinti, çok hızlı hareket, tutarlılık, plank/hang süreleri, kopma sayısı |
| İki istasyonlu firmware simülasyonu | `tests/duo_sim.cpp`: gerçek `climbtrack_duo.ino`, taklit Arduino + taklit kesmeli iki HC-SR04 + taklit joystick/RFID | kart atama, aynı sporcu iki istasyonda olamaz, eş zamanlı şınav + plank, menü açıkken diğer istasyon saymaya devam ediyor, geçersiz ölçüm sayılmıyor, doğru istasyon/kullanıcıya set JSON, ölçülen dinlenme, sensör kopması → geçersiz set, iki sensör hiç aynı yuvada tetiklenmedi |
| Uçtan uca yazılım zinciri | `tests/test_duo.py`: firmware simülasyonunun JSON çıktısı → gerçek `usb_bridge.py` → SQLite → API | iki istasyonun setleri, canlı satırları ve örnekleri karışmıyor; replay doğru istasyonun mesafelerini veriyor; Wi-Fi batch + USB tekrarı tek kayıt; LAN token/çerez/salt okunur |
| AI | `tests/test_app.py`, `test_duo.py` | 4 egzersiz için ayrı RF, kullanıcıya göre ayrık test, baseline, confusion matrix; öneri sınır dışına çıkmıyor; hareket modeli az veriyle eğitmeyi reddediyor |
| Eski sürüm uyumu | `test_rest.py`, `test_rfid.py`, eski firmware testleri | eski veri tabanı göçü, eski tek istasyon mesajları ve RFID cevapları çalışıyor |
| Panel (önceki sürüm) | Headless Chrome + sahte iki istasyon akışı (`tests/panel_feed_sim.py`) | iki 3D model ölçüme göre hareket ediyor, sparkline, replay, karşılaştırma, metrikler; konsol hatası yok |
| Önceki dört sayfalı panel (artık yok) | Headless Chrome (SwiftShader) ekran görüntüleri, 1440 px ve 640 px genişlik | Live Training (demo: şınav, squat, plank, hangboard; tekrar/yarım tekrar sayımı, plank kopması), Athletes, AI Coach (tahmin + öneri + açıklama), Model Lab; JavaScript konsol hatası yok. **Gerçek istasyon verisiyle yeni panel görsel olarak denenmedi** (yalnızca API testleriyle) |
| Panel API'si ve AI kuralları | `tests/test_ui_api.py` | eğitilmemiş model tahmin/öneri üretmiyor; yeniden eğitimde eski model dosyası siliniyor; gerçek veri yetersizliği egzersiz başına raporlanıyor; bench gerçek veriye sayılmıyor; `/api/dataset`, `/api/coach`, canlı ölçüm/sn |

Tümünü çalıştırmak: `python run_tests.py` (g++ olan makinede 6 C++ + 10 Python testi).

Sentetik model sonuçları (test kullanıcıları eğitimde yok, baseline balanced accuracy %50): şınav %60, squat %73, plank %64, hangboard %68 balanced accuracy. **Sentetik veridir, gerçek performans kanıtı değildir.**

## Gerçek donanımda test EDİLMEDİ
| Özellik | Risk / ne denenmeli |
|---|---|
| Kesmeli (interrupt) Echo ölçümü | Simülasyonda doğru. Gerçekte `sensor_test` ile karşılaştırın; değerler aynı olmalı |
| İkinci HC-SR04 (D9/D13) | **Ekip bildirdi:** fiziksel devrede iki HC-SR04 test edildi ve çalışıyor (21.12.2026). Bu oturumda donanım denemesi yapılmadı. Ana firmware'in (`climbtrack_duo`, kesmeli ölçüm) bu pinlerle gerçek kartta çalıştığı, ekibin hangi sketch ile test ettiğine bağlıdır: `sensor_test` ve `climbtrack_duo` ikisiyle de doğrulayın. Girişim: sensörler birbirine bakarsa yanlış mesafe olabilir |
| D9 (GPIO2) / D13 (GPIO12) açılış pinleri | Soğuk açılış, reset düğmesi, Arduino IDE ile yükleme ve ECHO bölücüsü takılıyken birkaç kez denenmeli. Riskler ve yedek pinler: `PIN_TABLOSU.md` |
| Echo gerilim bölücü | Arkadaşın devresinde var mı bilinmiyor: **ölçün** |
| Adafruit OLED çizimi | Yeni HEDEF / CIKIS ekranları yalnızca derlendi; simülasyon çalıştırılamadı. Gerçek ekranda taşma / okunabilirlik denenmeli |
| Yeni OLED/joystick akışı, buzzer sesleri | Kart girişi, HEDEF listesi, SW ile set başlat/bitir, SAĞ/SOL kullanıcı, aynı kartla çıkış (onaylı), tekrar/set/çıkış sesleri **gerçek kartta denenmedi** |
| PROG komutunun Wi-Fi'de taşınması | Komut uzunluğu 160 karakter sınırı içinde; Wi-Fi kanalında gerçek cihazla denenmedi |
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
