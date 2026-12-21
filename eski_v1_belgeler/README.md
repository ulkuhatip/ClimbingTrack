**Sınıf demosu için: DEMO_PLAN.md. Joystick menüsü ve gerçek dinlenme ölçümü: JOYSTICK_DINLENME.md.**

**48 saat teslim planı: önce BASLA_48_SAAT.md dosyasını oku. Bu sürüm SQLite ve yerel panel ekler; eski CSV yönergeleri alternatif olarak korunmuştur.**

# ClimbTrack — v0.1 başlangıç kiti
ESP32 tabanlı tırmanış antrenmanı izleme ve AI performans tahmini.

## Durum
Bu paket **ilk yazılım prototipi**dir. AI kodu ve bağımsız C++ hareket mantığı burada test edilir. Arduino eskizleri gerçek Deneyap Kart'a henüz yüklenmedi, devre doğrulanmadı. RFID, OLED, buzzer, otomatik dinlenme zamanlayıcısı ve Wi-Fi aktarımı sonraki entegrasyon aşamasıdır. İlk veri akışı USB seri ile gerçekleştirilir; kablosuz çalıştığı henüz iddia edilmez.

## Arkadaşla iş bölümü
- Donanım: kart modelini ve pinleri doğrula, HC-SR04 ile seri ölçümü çalıştır; kalibrasyon ve manuel karşılaştırmaları yap. Daha sonra ekran, RFID, buzzer.
- AI/yazılım: aşağıdaki komutlarla modeli çalıştır; veri şemasını koru; gerçek kayıtları etiketle ve değerlendir.
- Birlikte: gerçek antrenman senaryoları, demo ve entegrasyon. GitHub Desktop ile bu klasörü yeni repo yapabilirsiniz. Codex/Claude'a ayrı görevler verin, aynı anda aynı dosyayı değiştirmeyin. Gerçek CSV ve Wi-Fi şifrelerini repoya yüklemeyin.

## 1. Python (Windows, VS Code terminalinde)
```powershell
py -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python ai/generate_demo.py
python ai/model.py train data/demo.csv --mode demo
python ai/model.py predict data/demo.csv --mode demo --user D00 --exercise pullup --target 6 --rest 90
```
PowerShell aktivasyon politikası engellerse doğrudan `.venv\Scripts\python.exe` ile komutları çalıştırın.
576 satırlık örnek veri **sentetiktir**; yalnızca veri akışı ve AI yazılımı testi içindir. Çıktıdaki skor gerçek sporcu başarısı değildir. Model dosyaları ve metrikler artifacts/ altında üretilir. Random Forest modeli barfiks ve hang modu için ayrı eğitilir.

## 2. İlk donanım testi — doğrulama şart
**Sadece kartın Deneyap Kart 1A olduğu netleşirse aşağıdaki pinleri kullanın.**
USB üzerinden besleyin. Güç kesikken bağlantı yapın.
- HC-SR04 VCC → 5V, GND → GND, TRIG → D0 (GPIO23).
- ECHO → 1kΩ → düğüm → A0 (GPIO36); düğüm → 2kΩ → GND. Direnç değerleri bilinmiyorsa önce doğrulayın. 5V ECHO'yu doğrudan ESP32'ye bağlamayın.
- Arduino IDE'de doğru Deneyap Kart kart tanımını ve COM portu seçin. `firmware/sensor_test/sensor_test.ino` yükleyin.
- Serial Monitor 115200 baud: düz bir kartonu yaklaşık 20, 40 ve 60 cm mesafeye yerleştirin, 10 ölçüm alın. NO_ECHO varsa bağlantı/mesafe/yüzey kontrolü yapın.
- Eğer kart farklıysa pin eşlemesini resmî şemaya göre değiştirin.

Kaynaklar:
- Deneyap Kart 1A pin haritası: https://cdn.deneyapkart.org/media/upload/userFormUpload/1aEFElCmaq4bj1xLSLr6s0hStHNo2Slj.pdf
- HC-SR04 teknik bilgi: https://cdn.sparkfun.com/datasheets/Sensors/Proximity/HCSR04.pdf

## 3. Masaüstü hareket prototipi
`firmware/climbtrack/climbtrack.ino` yükleyin. Arduino Serial Monitor'`ü 115200 baud ve Newline ile açın. Duvardan insan taşıyan bir montaj yapmayın.
Örnek komut dizisi (ölçüm yerleşiminize göre eşikleri değiştirin):
```
USER U01
SESSION S01
PULL
TARGET 5
REST 90
CAL 25 40
START
```
Karton önce uzak (>40 cm), sonra yakın (<25 cm), sonra uzak konuma gelsin. Her konumda sensörün en az üç geçerli ölçüm yapabilmesi için biraz bekleyin. Uzak-yakın-uzak = bir tekrar. 5 tekrar yapın ve uzak konumdayken STOP gönderin. JSON set kaydı gelecektir. HANG komutuyla aynı sensörün yakın bölgede geçirdiği en uzun kesintisiz süreyi saniye olarak ölçün. Bu ilk test **maket hareketidir, gerçek asılma kuvveti veya gerçek barfiks değildir.**
Gerçek salonda sensörü antrenman bölgesinde güvenli şekilde, egzersiz yapan kişinin hareketini engellemeyecek biçimde kalibre edin. Hangboard ölçümü yakınlık tabanlı bir *pozisyon vekil ölçümü* olabilir: ayakların/kolların konumuna bağlıdır ve yerden kesilmiş olmayı tek başına kanıtlamaz. Manuel gözlemle karşılaştırılmadan gerçek tutuş süresi kabul etmeyin. İnsan ağırlığını taşıyan DIY yük hücresi montajı yok. İkinci HC-SR04 ileride sabit istasyon kurulumu için alınabilir, ilk testte gerekli değildir.

## 4. CSV kaydı
Arduino Serial Monitor'u kapatın, Python terminalini açın:
```powershell
python ai/collect_serial.py --port COM3 --source bench
```
COM3 örnektir; doğru portu seçin. Terminale aynı komutları yazın, Enter'a basın. Set kaydı gelince data/bench.csv içine eklenir. Her farklı ziyaret için benzersiz session kullanın. Hatalı ölçümler kaydedilmez. REST komutu planlanan dinlenmedir; `usb_bridge.py` ile SQLite'a yazılan kayıtlarda gerçek dinlenme ölçülür (bkz. JOYSTICK_DINLENME.md). Bu eski CSV toplayıcı `rest_measured` bayrağını yazmaz. Kartonla yapılan kayıtlar model eğitiminin gerçek verisi olarak kabul edilmez.

## 5. Gerçek veri ve model
Bir satır = bir tamamlanmış set. data/real_template.csv şeması:
- user_id anonim kullanıcı kodu; session_id seans kodu; set_index seanstaki set sırası
- exercise pullup (tekrar) / hang (saniye)
- target önceden belirlenen hedef; actual ölçülen gerçek tekrar/süre
- rest_before_s önceki setten sonraki gerçekleşen dinlenme (saniye)
- source sensor (doğrulanmış sensör), manual (manuel gerçek gözlem), bench, synthetic
- recorded_at zaman damgası (ISO 8601)
Gerçek ölçümleri manuel sayımla/testle doğrulayın, hangboard sensörü güvenilir olmazsa gerçek tutuşu manuel olarak kaydedin. Katılımcılar gönüllü ve anonim olsun; ilave zorlayıcı egzersiz yaptırmak yerine olağan antrenmanlarından kayıt alın. Her egzersiz için hem hedefini tamamlayan hem tamamlayamayan setlere doğal olarak ihtiyaç var; başarısızlık yaratmak için sporcuyu zorlamayın.
İlk hedef: mümkünse 8–12 kullanıcı × 2 seans × her egzersizde 2–3 normal set; sayı yeterlilik garantisi değil. Veri az olursa pilot olarak raporlayın. Tarih sırası ve kullanıcı ayrımı korunmalı. Aynı kullanıcının önceki setleri yalnızca geçmiş girdilerdir.
```powershell
python ai/model.py train data/real.csv --mode real
python ai/model.py predict data/real.csv --mode real --user U01 --exercise pullup --target 6 --rest 90
```
Model **set başlamadan** hedef tamamlama olasılığına ilişkin kalibre edilmemiş skor üretir. Önceki sonuçlar, son 3 set ortalaması/başarısı, planlanan hedef ve dinlenme, set sırası girdi; mevcut setin gerçekleşen performansı etikettir. Gerçek, sentetik ve masaüstü kayıtları karıştırılmaz. Eğitim/test farklı kullanıcılardan ayrılır. Dummy sınıflandırıcı ile karşılaştırılır. Accuracy, balanced accuracy, F1, Brier raporlanır. Az veri olduğunda model eğitilmez veya genellenebilirlik iddiası yapılmaz. Farklı hedefler için model skorları gösterilebilir; sistem antrenman güvenliği, sakatlık riski ya da yorgunluğu ölçmez ve otomatik yük artışı önermemelidir.

## 5b. Dashboard bölümleri
- Kullanıcı ve geçmiş performans: veri kaynağı (sentetik / gerçek sensor+manual / masaüstü test) ve kullanıcı seçilir; kullanıcı kartı set, seans, başarı oranı, ortalama ve en iyi değeri gösterir; grafik set sırasına göre hedef (kesikli) ve gerçekleşeni (içi boş nokta = hedef tamamlanmadı) çizer. Kaynaklar karışmaz.
- Model değerlendirme: kullanıcıya göre ayrılmış test setinde Random Forest ve baseline (DummyClassifier prior) için Accuracy, Balanced Accuracy, F1, Brier ve 2×2 confusion matrix ([[TN, FP], [FN, TP]]).
- API: /api/history/users?source=synthetic|real|bench, /api/history?source=…&exercise=pullup|hang&user=D00. Eski artifacts/*_metrics.json dosyalarında confusion matrix yoksa "Modeli eğit" ile yeniden eğitin.

## 6. Sınıf demosu ve sonraki kilometre taşları
1. Mesafe testi: cetvel ile gerçek mesafe ve sensor değerlerini göster.
2. Pull-up maketi: 10 uzak-yakın-uzak döngüsü; manuel ve cihaz sayımını karşılaştır. Gerçek gym videosuyla fiziksel test de gösterilebilirse iyi olur.
3. Hang modu: kartonu yakın bölgede belirli süre tut, kronometreyle kıyasla. Bunun pose simülasyonu olduğu açıkça söylenmeli.
4. RFID (RC522, 3.3V SPI): kod hazır, kurulum ve bağlantı için **RFID_KURULUM.md**. OLED (I2C) kart modeli doğrulandıktan sonra.
5. Buton/joystick ile seans başlat, ekran/buzzer ile geri sayım, otomatik dinlenme ölçümü; setleri eller serbest şekilde takip et.
6. USB ile doğrulanan JSON veri formatını yerel Wi-Fi HTTP API'ye taşı. Sonraki adımda ESP32 istemci, Python sunucu.
7. AI: eğitim komutu, gerçek/sentetik ayrımı, test metrikleri ve iki aday hedefin skorlarını göster. Gerçek veri yeterli değilse yalnızca demo olarak sun.
8. Test sonuçlarını data/test_log.csv içinde kaydet; screenshot ve kısa video al. Gerçek donanım sonuçlarını boşken doldurulmuş gibi sunma.
