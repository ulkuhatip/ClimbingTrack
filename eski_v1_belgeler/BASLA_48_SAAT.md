# ClimbTrack — 48 saatlik demo planı
**Öncelik:** Sınıfta sensörün canlı ölçümü, gerçek masaüstü setinin SQLite'a kaydı, sentetik AI modelinin canlı tahmini. Tam özellikler söz konusu süre içinde garanti değildir. Gerçek barfiks/hangboard testi ancak güvenli mevcut ekipman ve uygun kalibrasyonla; masada karton hareketi simülasyondur. RFID, OLED, buzzer ve gerçek antrenman yük ölçümü bu sürümde henüz tamamlanmamıştır.

## 1. Bilgisayarda tek kişi yapabilir
Zip'i çıkar. VS Code ile ClimbTrack_48saat klasörünü aç. Terminal:
```powershell
py -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe app.py --demo
```
Tarayıcı: http://127.0.0.1:8000
Program `data/climbtrack.sqlite` dosyasını **otomatik oluşturur**. 576 sentetik kaydı yükler ve Random Forest modellerini eğitir. Sentetik veri panelde özellikle işaretli. Bu, gerçek öneri doğruluğu kanıtı değil.
Veri tabanı: users, sessions, sets, live_state. Her set kullanıcı + seans + sıra + egzersiz + veri kaynağı ile ayırt edilir, tekrar eklemeler engellenir. MySQL, PostgreSQL, XAMPP ve bulut hesabı gerekmez.

## 2. Donanım (aynı anda arkadaşın)
Kartın revizyonunu doğrulayın. **README.md** içindeki 1A pin şeması yalnızca kart gerçekten 1A ise kullanılmalı; 5V Echo koruması zorunlu.
Arduino IDE'de önce sensor_test.ino, sonra climbtrack.ino yükle. Mesafeyi seri monitörde doğrula. Sonra seri monitörü kapat.
Python uygulaması çalışırken VS Code'da ikinci terminal:
```powershell
.venv\Scripts\python.exe usb_bridge.py --port COM3 --source bench
```
COM3 örnektir, Arduino IDE'de gösterilen doğru portu seç. Panelde mesafe değerinin canlı değiştiğini görmelisin.

İkinci terminale sırayla aşağıdaki komutları yaz:
```
USER U01
SESSION demo01
PULL
TARGET 5
REST 90
CAL 25 40
START
```
Kartonu sensörden yaklaşık 50 cm uzakta tut; sonra 20 cm'ye yaklaştır ve tekrar 50 cm'ye çek. Her pozisyonda yaklaşık yarım saniye bekle. Beş döngü yap. Uzak konumdayken `STOP`. Panelde kayıt otomatik görünür. CAL değerleri sadece örnek; sensör verisine göre kalibre et. SENSOR_TEST eskizi yalnızca cm yazdırır, panel ile çalışması için CLIMBTRACK eskizi yüklenmeli.

Hangboard simülasyonu: `SESSION demo02`, `HANG`, `TARGET 5`, `START`. Önce uzak, yakın pozisyonda 5 saniye, sonra uzak konum; `STOP`. Yakın bölge süresi kaydedilir. Bu gerçek asılma kuvveti ölçümü değildir; gerçek salonda pozisyon sinyalinin tutuşla uyuşması manuel gözlemle test edilmeli.
REST komutu yalnızca **planlanan** dinlenmeyi (geri sayım) ayarlar. Gerçek dinlenme artık firmware tarafından ölçülür: önceki setin STOP anından bu setin START anına kadar geçen süre `rest_before_s` olarak kaydedilir, panelde "ölçüldü" yazar. Seansın ilk setinde önceki set olmadığı için plan değeri yazılır ve "plan" olarak işaretlenir. Joystick menüsü ve dinlenme ayrıntısı: `JOYSTICK_DINLENME.md`; sınıf demosu: `DEMO_PLAN.md`.
Her yeni seans için yeni SESSION kodu kullan. Aynı seans/egzersiz/set tekrar gönderilirse veritabanı ikinci kopyayı oluşturmaz.

## 3. AI demosu
Panelde Model: Sentetik demo; Kullanıcı: D00; Egzersiz: Barfiks; Hedef: 6; Dinlenme: 90; Set: 1; **Tahmin et**. Hedefi değiştirip skoru karşılaştırın. Bu skor Random Forest'ın çıktısı ve gerçek sporcu tavsiyesi değildir.
Gerçek veri ile eğitmek için doğrulanmış gönüllü ölçümleri gerekir. Masaüstü karton verilerini gerçek modele katmayın. `--source sensor` yalnızca salonda manuel karşılaştırma ile doğrulanmış gerçek ölçüm için kullanılmalı. Panelde Gerçek veri modeli → Modeli eğit. Yetersiz veri olursa hata veya yetersiz veri mesajı beklenir. İki günde güvenilir genelleme iddiası yapmayın.

## 4. İsteğe bağlı Wi-Fi — USB çalıştıktan sonra
Firmware'de ENABLE_WIFI=0 varsayılandır. Kodu bu haliyle yükleyip USB testini yapın; Wi-Fi için sonra aşağıdaki:
- Telefon hotspot'u gibi güvenilen özel 2.4GHz ağı kullan; ESP32 ve PC aynı ağda olmalı. Okul ağında cihazlar birbirini göremeyebilir.
- Windows PowerShell: `ipconfig` ile PC'nin yerel IPv4 adresini bul.
- `wifi_config.h.example` dosyasını aynı firmware klasörü içinde `wifi_config.h` olarak kopyala; SSID, şifre, URL (PC IP), rastgele uzun demo anahtarını düzenle. Git'e koyma.
- ENABLE_WIFI=1 yap ve yeniden yükle.
- İlk terminalde uygulamayı durdur. Aşağıdaki komutlarda token örnek yerine kendi seçtiğin aynı değeri gir:
```powershell
$env:CLIMBTRACK_TOKEN="UZUN_RASTGELE_DEMO_ANAHTARI"
.venv\Scripts\python.exe app.py --demo --lan
```
- Windows güvenlik duvarı sorarsa yalnızca güvendiğin özel ağ için izin ver. Port yönlendirme yapma; internete açma.
- USB seri köprüsü (veya Arduino Serial Monitor) ile set komutlarını ver. STOP sonrasında HTTP status 200 + panelde kayıt başarı göstergesidir. Aynı USB ve Wi-Fi bench kaydı ikinci kez eklenmez. USB köprüsü canlı mesafe gösterir; Wi-Fi yalnızca tamamlanan seti POST eder. Ağ çalışmazsa USB demosuna geri dön. Wi-Fi fiziksel cihaz üzerinde henüz denenmemiştir.

## 5. Sınıfta 3 dakikalık akış
1. Paneli aç, sentetik ve masaüstü kayıt sayısını göster.
2. Cetvel/karton ile mesafe değişimini göster; bu gerçek sensör kanıtı.
3. Beş yaklaş-uzaklaş döngüsü yap, cihazın tekrar sayısını göster. STOP sonrası SQLite kaydı.
4. HANG modunda beş saniye yakın bölge simülasyonu; süreyi göster.
5. AI panelinden sentetik model tahmini ve metrikleri göster; gerçek veri toplamanın sonraki aşama olduğunu açıkça söyle.
6. Wi-Fi başarırsa HTTP 200 ve SQLite kaydını göster, başaramazsa USB ile gerçek zinciri göster.
7. Donanım (RFID/OLED vb.) zaman kalırsa tek tek entegre edilir; çalışmayan özellikleri tamamlanmış gibi sunma.

## Yazılım testi
```powershell
.venv\Scripts\python.exe tests/test_app.py
```
Bu test bilgisayar üzerinde geçici bir SQLite dosyası, HTTP API, veri kaynağı ayrımı ve model eğitim/tahmin akışını test eder. Gerçek ESP32, sensör, USB ve Wi-Fi testini yerine geçmez.
