# Sınıf demosu senaryosu (iki sporcu, bir ESP32, ~10 dakika)

Kural: her iddia en az iki yerde görünür (OLED, panel, köprü terminali, cetvel, kronometre). Masada el/kartonla yapılan hareket
**simülasyondur**, gerçek sporcu ölçümü değildir. Bu kayıtlar `bench` kaynağıyla tutulur ve panelde “Cihaz ölçümü” olarak işaretlenir.
Hesaplardaki eski antrenmanlar yerel demo için hazırlanmış **örnek geçmiştir**: panelde “Örnek geçmiş” olarak ayrı gösterilir.

## Hazırlık
- [ ] `python run_tests.py` → ALL PASSED.
- [ ] Kart baskısı kontrol edildi (Deneyap Kart / 1A). Her iki Echo hattında 1k/2k bölücü var, çıkış ≤ 3.4 V ölçüldü.
- [ ] İstasyon 1: sensör masada yukarı bakıyor (şınav). İstasyon 2: ~1 m uzakta, yukarı bakıyor (plank). Sensörler birbirine bakmıyor.
- [ ] Arduino Serial Monitor **kapalı**. Açık olanlar: `python app.py --demo` ve `python usb_bridge.py --port COMx --source bench --quiet`.
- [ ] Panel: `http://127.0.0.1:8000`. Hesaplar `User 1`, `User 2`, `Coach`; parola `123` (yalnızca bu bilgisayardaki yerel demo).
- [ ] Kartlar: 62685B51 → User 1 (U01), E0544558 → User 2 (U02). İlk açılışta otomatik kaydedilir.
- [ ] Kronometre, cetvel, karton. Wi-Fi denenecekse hotspot açık, `wifi_config.h` hazır (bu dosya GitHub'a gönderilmez).

## Akış
| # | Ne gösterilir | Nasıl | Kanıt |
|---|---|---|---|
| 1 | Hazır geçmiş | Coach ile giriş → **Sporcular** → User 1 / User 2 | Dört hareket için gelişim grafikleri dolu, “Örnek geçmiş” etiketi; User 1 ileri, User 2 başlangıç seviyesi |
| 2 | Gönderilmiş program | **Antrenman Programları** → User 1 | Başlangıç programı, set/hedef/dinlenme ve “Neden?” gerekçeleri; “örnek verilerle eğitilmiş model (gerçek sporcu modeli değildir)” |
| 3 | Pasif istasyonlar | **Canlı Antrenman** | İki kart “Pasif · RFID kartı bekleniyor”, 3D figürler hareketsiz; şerit “Bağlı · USB” |
| 4 | RFID girişi, İst.1 | Kart 1'i okut | OLED: “> HEDEF / CIKIS”, alt satır “PROGRAM: ANTRENOR”; panelde İst.1 User 1 ile aktifleşir, İst.2 pasif kalır |
| 5 | Program cihazda | HEDEF → liste: SINAV / SQUAT / PLANK / HANGBOARD, her satırda “0/3 SET” | Panel → Antrenman Programları: “Cihaza yüklendi · İstasyon 1” |
| 6 | İkinci sporcu | Kart 2'yi okut (boş istasyona, İst.2'ye gider) | OLED alt satır “SAG/SOL: KULLANICI”, başlıkta [1] 2 etiketi; panelde iki istasyon aktif |
| 7 | Şınav seti | SAĞ/SOL ile User 1 → SINAV → “SW: SET 1 BASLAT”. Kartonla tam tekrarlar | Her tam tekrarda kısa bip; OLED “8/12 TEKRAR”; panelde sayaç ve 3D figür aynı anda |
| 8 | Hedef seti bitirmez | Hedefi geç | OLED “HEDEF +2 DEVAM!”, set sürer; hedef çubuğu doluyor ama set kapanmıyor |
| 9 | Diğer sporcu kesilmez | User 1 seti sürerken SAĞ/SOL ile User 2'ye geç → PLANK → SET BASLAT | İst.1 sayacı ve figürü devam eder; joystick yalnız seçili istasyonu yönetir |
| 10 | Set kaydı | User 1'e dön, SW: SETI BITIR | Farklı set bitiş sesi; OLED “SET 1/3 KAYDEDILDI”, dinlenme sayacı; panelde “Bu antrenmanda kaydedilen setler” tablosu |
| 11 | Geçersiz ölçüm | Sensörü elle kapat | OLED “SENSOR YOK”, panelde “Sensör ölçümü geçersiz · figür durduruldu”, sayaç artmaz |
| 12 | İnceleme | Panelde bir istasyonun **İncele** düğmesi | O istasyon büyür, diğeri küçük kartta canlı akmaya devam eder |
| 13 | Çıkış | User 2 set yokken kart 2'yi tekrar okut. User 1 set sürerken kart 1'i okut | User 2: çıkış sesi, panelde İst.2 pasif. User 1: “SET DEVAM EDIYOR” onayı → KAYDET VE CIK |
| 14 | AI önerisi | Antrenman Programları → User 1 (“yeni öneri” rozeti) | Öneri son antrenmana göre: tutulan hedef artar, zorlanılan hedef korunur/azalır; kısa gerekçe |
| 15 | Koç düzenler, onaylar | Bir hedefi değiştir (değişen kutu sarı), **Onayla ve gönder** | “Sporcunun bir sonraki RFID girişinde cihaza yüklenecek” |
| 16 | Program cihaza iner | Kart 1'i tekrar okut → HEDEF | Yeni hedefler OLED'de; panelde “Cihaza yüklendi” |
| 17 | Sporcu paneli | Çıkış → User 1 / 123 | Yalnız kendi verisi: Programım, Antrenman Geçmişim (yeni “Cihaz ölçümü” antrenmanı), Gelişimim |

## Söylenecek cümleler
- “Ölçtüğümüz tek şey sensörle en yakın yüzey arasındaki mesafe. Tam/yarım tekrar bu mesafenin kalibrasyon aralığına oranı; eklem açısı veya form değil.”
- “3D figür mesafeye dayalı temsili bir görselleştirme, iskelet takibi değil. Kart okutulmamışsa ya da ölçüm geçersizse hareket etmez.”
- “Hazır geçmiş, yerel demo için hazırlanmış örnek veridir. Cihazda yapılan antrenmanlar ayrı işaretlenir, karıştırılmaz.”
- “Öneri Random Forest tahmini ve kurallarla hazırlanıyor; örnek veride eğitildiği için gerçek sporcu modeli değil. Son kararı antrenör veriyor.”
- “Sporcu hedefi geçebilir; set ancak SW ile bitirildiğinde kaydedilir.”

## Donanımsız demo (ESP32 yoksa)
Sanal cihaz, firmware'in JSON mesajlarını üretip USB köprüsünün kullandığı yoldan geçirir. Kayıtlar **ayrı** bir dosyaya yazılır,
gerçek `data/climbtrack.sqlite` kullanılmaz. Bu bir simülasyondur; öyle söyleyin.
```powershell
$env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"
python app.py --demo          # 1. terminal
$env:CLIMBTRACK_DB="data/demo_cihaz.sqlite"
python demo_cihaz.py          # 2. terminal (koç onayını panelde siz verirsiniz; gözetimsiz: --onayla, kısa dinlenme: --hizli)
```
Akış: User 1 (İst.1, şınav 3 set, hedefi aşar) ile User 2 (İst.2, plank 3 set, son seti hedefin altında) aynı anda çalışır →
ikisi de çıkar → antrenman kaydı + AI önerisi → betik koç onayını bekler → User 1 yeniden kart okutur → onaylanan program PROG
komutuyla sanal cihaza iner. Panelde Canlı Antrenman, Sporcular ve Antrenman Programları bu akışı izler.

## B planları
| Sorun | Çözüm |
|---|---|
| İkinci sensör NO_ECHO | `config.h` `ENABLE_STATION2 0`, tek istasyonla devam |
| OLED yok | Firmware ekransız devam eder; panel ve köprü terminali yeter |
| RFID okumuyor | Seri komutlar `S1 USER U01`, `S2 USER U02`; çıkış `S1 LOGOUT` |
| Wi-Fi | USB köprüsüne dön |
| ESP32 hiç bağlanmıyor | Yukarıdaki donanımsız demo; “donanım verisi değil” diye açıkça belirtin |
| Panel 3D açılmıyor (eski tarayıcı) | Sayaçlar ve tablolar yine çalışır; Chrome/Edge güncel sürüm kullanın |
