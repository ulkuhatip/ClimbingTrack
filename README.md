# ClimbTrack – AI-Powered Motion Analysis and Remote Training System

Tek ESP32 (Deneyap Kart / 1A v1, ESP32-WROVER-E) ve tek breadboard üzerinde **iki bağımsız antrenman istasyonu**. Her istasyonda bir HC-SR04 vardır. RFID, OLED, joystick ve buzzer ortaktır. Veriler USB (veya isteğe bağlı Wi-Fi) ile Python sunucusuna, SQLite'a ve antrenör paneline gider. Her antrenmandan sonra AI (Random Forest + güvenli kurallar) sporcunun bir sonraki programını önerir; antrenör web panelinde düzenleyip onaylar, program sporcunun bir sonraki RFID girişinde cihaza iner.

Egzersizler: **şınav, squat** (tekrar, tam/yarım hareket, tempo, tutarlılık) ve **plank, hangboard** (pozisyonda kalma süresi, kopma).

> Tek ultrasonik sensör yalnızca mesafe ölçer: eklem açısını, vücut formunu veya hangboard yükünü **ölçemez**. Paneldeki 3D figür sensör verisine dayalı bir görselleştirmedir, gerçek 3D iskelet takibi değildir. Masada el/karton ile yapılan hareket simülasyondur ve `bench` olarak kaydedilir. Yerel demodaki hazır antrenmanlar örnek geçmiştir: ayrı tutulur ve panelde “Örnek geçmiş” olarak etiketlenir; demo AI modeli gerçek sporcu modeli değildir.

## Hızlı başlangıç
```powershell
py -m venv .venv; .venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python run_tests.py                 # yazılım testleri
python app.py --demo                # http://127.0.0.1:8000 · User 1 / User 2 / Coach, parola 123 (yalnızca yerel demo)
python usb_bridge.py --port COM3 --source bench --quiet   # ESP32 takılıyken, ayrı terminal
# ESP32 yoksa: $env:CLIMBTRACK_DB="data/demo_cihaz.sqlite" ile hem app.py --demo hem python demo_cihaz.py (sanal cihaz)
```
Firmware: `firmware/climbtrack_duo/climbtrack_duo.ino` (Arduino IDE, kart: Deneyap Kart / Deneyap Kart 1A). İkinci sensör takılı değilse `config.h` içinde `ENABLE_STATION2 0`.

## Panel
**Antrenör:** Canlı Antrenman (iki istasyon aynı anda; 3D figür yalnızca RFID girişli istasyonda ve geçerli ölçümle hareket eder, diğeri pasif), Sporcular (antrenman geçmişi, gelişim grafikleri), Antrenman Programları (AI önerisi → düzenle → onayla ve gönder; cihaza teslim durumu).
**Sporcu:** Programım, Antrenman Geçmişim, Gelişimim (yalnızca kendi verisi ve antrenörün gönderdiği programlar).

**Cihaz (OLED + joystick):** kart okut → `HEDEF / CIKIS` → hareket listesi (SINAV, SQUAT, PLANK, HANGBOARD) → `SET 1/3 · 8/12 TEKRAR · SW: SETI BITIR`. Hedefe ulaşmak seti bitirmez; set SW ile kaydedilir. Aynı kart tekrar okutulunca antrenman biter, antrenör için yeni öneri hazırlanır. İki sporcu açıkken SAĞ/SOL kullanıcı seçer; diğer istasyon kesilmez.

## Belgeler
| Dosya | İçerik |
|---|---|
| [KURULUM.md](KURULUM.md) | Adım adım kurulum (önce tek sensör, sonra ikinci), kalibrasyon, Wi-Fi, antrenör cihazları, dosyaların görevi |
| [PIN_TABLOSU.md](PIN_TABLOSU.md) | Güncel pin tablosu (arkadaşın devresi + ikinci sensör), gerilim bölücü, çakışma analizi |
| [PROTOKOL.md](PROTOKOL.md) | JSON mesajları (`live`, `set`, `rfid` …) ve komutlar |
| [DEMO_SENARYOSU.md](DEMO_SENARYOSU.md) | Sınıf demosu akışı, söylenecekler, B planları |
| [BLYNK_KURULUM.md](BLYNK_KURULUM.md) | İsteğe bağlı Blynk Cloud aktarımı (varsayılan kapalı): hesap, şablon, datastream V0–V9, web/mobil panel |
| [TEST_DURUMU.md](TEST_DURUMU.md) | Neyin test edildiği, **neyin gerçek donanımda test edilmediği** |
| `eski_v1_belgeler/` | Önceki tek istasyon sürümünün belgeleri (eski pin planı: güncel devrede geçerli değil) |

## Mimari
```
HC-SR04 #1 ─┐                     ┌─ USB seri (JSON satırları) ─ usb_bridge.py ─┐
HC-SR04 #2 ─┤                     │                                              ├─ ingest.py ─ SQLite ─ app.py ─ panel (2× 3D, replay, AI)
RFID, OLED, ├─ ESP32 (2 istasyon) ┤                                              │      users / sessions / sets / live_state /
joystick,   │  sıralı ölçüm,      └─ Wi-Fi (isteğe bağlı, token) ─ /api/ingest ──┘      samples / set_labels / user_limits
buzzer     ─┘  millis() durumları                                                  ai/model.py, ai/capacity_model.py (RF) · planner.py (öneri → onay → PROG)
```

## Veri kaynakları (karıştırılmaz)
`synthetic` (örnek geçmiş / sentetik AI verisi) · `bench` (masaüstü sensör testi) · `sensor` (doğrulanmış gerçek sensör) · `manual` (manuel gerçek kayıt). Model eğitimi ve grafikler her zaman tek kaynak grubunu kullanır. Replay ve 2. model yalnızca `bench`/`sensor` (gerçek sensör örnekleri) kullanır. Panelde `synthetic` “Örnek geçmiş”, diğerleri “Cihaz ölçümü” olarak ayrı gösterilir. Gerçek veri yetersizse gerçek veri modeli eğitilmez ve sonuç üretmez; panel bunu açıkça gösterir.
