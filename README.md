# ClimbTrack – AI-Powered Motion Analysis and Remote Training System

Tek ESP32 (Deneyap Kart / 1A v1, ESP32-WROVER-E) ve tek breadboard üzerinde **iki bağımsız antrenman istasyonu**. Her istasyonda bir HC-SR04 vardır. RFID, OLED, joystick ve buzzer ortaktır. Veriler USB (veya isteğe bağlı Wi-Fi) ile Python sunucusuna, SQLite'a ve antrenör paneline gider. Random Forest modelleri sonraki setin başarı skorunu ve kullanıcının sınırları içinde hedef önerisi üretir.

Egzersizler: **şınav, squat** (tekrar, tam/yarım hareket, tempo, tutarlılık) ve **plank, hangboard** (pozisyonda kalma süresi, kopma).

> Tek ultrasonik sensör yalnızca mesafe ölçer: eklem açısını, vücut formunu veya hangboard yükünü **ölçemez**. Paneldeki 3D figür sensör verisine dayalı bir görselleştirmedir, gerçek 3D iskelet takibi değildir. Masada el/karton ile yapılan hareket simülasyondur ve `bench` olarak kaydedilir. Sentetik AI verisi ayrı tutulur ve öyle etiketlenir.

## Hızlı başlangıç
```powershell
py -m venv .venv; .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run_tests.py                 # yazılım testleri
python users.py seed-team           # arkadaşın iki RFID kartı
python accounts.py setup --demo-athlete P00   # bir kez: giriş hesapları, parolaları ekrana yazar
python app.py --demo                # http://127.0.0.1:8000  (Live Training → "Demo modunu başlat")
python usb_bridge.py --port COM3 --source bench --quiet   # ESP32 takılıyken, ayrı terminal
```
Firmware: `firmware/climbtrack_duo/climbtrack_duo.ino` (Arduino IDE, kart: Deneyap Kart / Deneyap Kart 1A). İkinci sensör takılı değilse `config.h` içinde `ENABLE_STATION2 0`.

## Giriş ve roller
Her kullanıcı `/login` sayfasından girer. **Antrenör** bütün paneli görür ve program oluşturur. **Sporcu** yalnızca kendi programını, hedeflerini, geçmişini ve hareket analizini görür; hedefleri yalnızca sporcu onaylar. Yetki sunucuda her istekte kontrol edilir (`app.py`, `auth.py`).

## Kişisel antrenman programı
Random Forest Regressor sporcunun sonraki setteki kapasitesini tahmin eder, `planner.py` girilen sınırlar içinde set, hedef ve dinlenme önerir. Sporcu onaylayınca hedef USB veya Wi-Fi ile ESP32'ye gider. Hedef tutmazsa kalan setler yeniden hesaplanır ve tekrar onay istenir. Veri yetersizse model kullanılmaz ve bu açıkça yazılır.

## Antrenör paneli
Beş sayfa: **Live Training** (iki istasyonun 3D figürü, tekrar/süre/hedef/dinlenme, bağlantı ve veri akışı, demo modu), **Athletes** (profiller, geçmiş, gelişim, karşılaştırma, replay, RFID kartları), **Training Plans** (programlar, hedef değişiklikleri, onaylar), **AI Coach** (kişisel analiz, sonraki set tahmini, sınırlar içinde hedef önerisi ve dayanak açıklaması), **Model Lab** (veri setleri, RF parametreleri, eğitim/test ayrımı, metrikler, confusion matrix, baseline). Demo modu iki sanal sporcuyu tarayıcıda simüle eder; sunucuya ve veri tabanına hiçbir şey yazmaz.

## Belgeler
| Dosya | İçerik |
|---|---|
| [KURULUM.md](KURULUM.md) | Adım adım kurulum (önce tek sensör, sonra ikinci), kalibrasyon, Wi-Fi, antrenör cihazları, dosyaların görevi |
| [PIN_TABLOSU.md](PIN_TABLOSU.md) | Güncel pin tablosu (arkadaşın devresi + ikinci sensör), gerilim bölücü, çakışma analizi |
| [PROTOKOL.md](PROTOKOL.md) | JSON mesajları (`live`, `set`, `rfid` …) ve komutlar |
| [KOMUT_PROTOKOLU.md](KOMUT_PROTOKOLU.md) | Hedef önerisi protokolü: OLED/joystick tarafının kullanacağı komutlar ve firmware fonksiyonları |
| [SENTETIK_VERI.md](SENTETIK_VERI.md) | Plan verisinin simülasyon varsayımları, regresyon modelinin girdileri ve sonuçları |
| [DEMO_SENARYOSU.md](DEMO_SENARYOSU.md) | Sınıf demosu akışı, söylenecekler, B planları |
| [TEST_DURUMU.md](TEST_DURUMU.md) | Neyin test edildiği, **neyin gerçek donanımda test edilmediği** |
| `eski_v1_belgeler/` | Önceki tek istasyon sürümünün belgeleri (eski pin planı: güncel devrede geçerli değil) |

## Mimari
```
HC-SR04 #1 ─┐                     ┌─ USB seri (JSON satırları) ─ usb_bridge.py ─┐
HC-SR04 #2 ─┤                     │                                              ├─ ingest.py ─ SQLite ─ app.py ─ panel (2× 3D, replay, AI)
RFID, OLED, ├─ ESP32 (2 istasyon) ┤                                              │      users / sessions / sets / live_state /
joystick,   │  sıralı ölçüm,      └─ Wi-Fi (isteğe bağlı, token) ─ /api/ingest ──┘      samples / set_labels / user_limits
buzzer     ─┘  millis() durumları                                                  ai/model.py (RF, 4 egzersiz) · ai/motion_model.py
```

## Veri kaynakları (karıştırılmaz)
`synthetic` (sentetik AI verisi) · `bench` (masaüstü sensör testi) · `sensor` (doğrulanmış gerçek sensör) · `manual` (manuel gerçek kayıt). Model eğitimi ve grafikler her zaman tek kaynak grubunu kullanır. Replay ve 2. model yalnızca `bench`/`sensor` (gerçek sensör örnekleri) kullanır. Demo modu verisi bunların hiçbiri değildir: yalnızca tarayıcıda yaşar. Gerçek veri yetersizse gerçek veri modeli eğitilmez ve sonuç üretmez; panel bunu açıkça gösterir.
