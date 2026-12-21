# Sınıf demosu planı: neyi nasıl kanıtlarız

Amaç: hocanın her özelliği **kendi gözüyle** görmesi. Kural: her iddia için en az iki bağımsız yerde kanıt (OLED, seri monitör / köprü terminali, panel, telefon kronometresi, cetvel). Çalışmayan ya da fiziksel olarak denenmemiş bir şeyi çalışıyor gibi sunmuyoruz.

## Kanıtlaması kolay olanlar (doğrudan görünür)
| Özellik | Kanıt | Nerede |
|---|---|---|
| Sensör mesafe ölçüyor | Karton/eli 20, 40, 60 cm'ye koy, **cetvelle** yan yana. Sensörü elle kapat: değer düşer; çok uzak/yumuşak yüzey: `NO ECHO`. | OLED alt satır, köprü terminali `distance=`, panel "Mesafe" kartı (üçü aynı anda değişir) |
| Tekrar sayımı | Hocadan kartonu **kendisinin** uzak-yakın-uzak hareket ettirmesini iste. Sensör önünde küçük titreme sayılmaz (histerezis + 3 ardışık ölçüm). | OLED büyük sayı + buzzer tık, terminal `NEAR`/`FAR`, panel "Tekrar" |
| OLED, buzzer | Görünür / duyulur. Hedefe ulaşınca farklı ses, set sonunda uzun bip. | Cihaz |
| Joystick menüsü | Kullanıcı/egzersiz/hedef değiştir, butonla seti başlat/durdur. | OLED + terminalde her olay için `JOY RIGHT -> target=6` satırı |
| SQLite kaydı | STOP sonrası panel tablosunda yeni satır. | Panel "Veri tabanı kayıtları" |

## Kanıtlaması zor olanlar ve öneriler

### 1. "Kayıt gerçekten veri tabanında mı, yoksa sadece ekranda mı?"
Panel bir web sayfası olduğu için "uydurma tablo" gibi görünebilir.
- **Demo:** STOP'tan sonra ayrı bir terminalde doğrudan SQLite dosyasını sorgula:
  ```powershell
  .venv\Scripts\python.exe -c "import db;[print(r) for r in db.rows('bench',3,extra=True)]"
  ```
  Aynı satır (kullanıcı, set, tekrar, dinlenme, saat) görünür. Daha da görsel: **DB Browser for SQLite** ile `data/climbtrack.sqlite` dosyasını aç, `sets` tablosunu göster (dosyayı açıkken yazma kilitlenebilir, sadece okuma için aç, sonra kapat).
- Aynı seti ikinci kez gönderince terminalde `duplicate ignored`: veri tabanının kendi kuralı (UNIQUE) çalışıyor.

### 2. Hangboard süresi
Ölçülen şey sensöre yakın kalma süresi. Gerçek asılma veya yük **değil**.
- **Demo:** Hoca telefonda kronometre tutsun, sen kartonu ~5 sn yakında tut. OLED'deki süre ile kronometre arasında genelde 0.3 sn'den az fark beklenir (3 ölçümlük onay gecikmesi ~0.25 sn).
- Açıkça söyle: "Bu bir **pozisyon vekil ölçümü**; gerçek salonda manuel gözlemle doğrulanması gerekir."

### 3. Gerçek dinlenme süresi
Sayının "ayarlanan değer mi, ölçülen mi" olduğu dışarıdan anlaşılmaz.
- **Demo:** Planlanan dinlenmeyi joystick ile **60 sn** yap. Set 1'i bitir, hoca STOP anında telefon kronometresini başlatsın. ~25 sn sonra (planla bilerek farklı) butona bas, set 2 başlasın, kronometreyi durdur.
- Panel tablosunda set 2: `Dinlenme ≈ 25`, "Dinlenme türü: **ölçüldü**". 60 değil: yani ölçülmüş. Set 1 "plan" yazar (seansın ilk seti, önceki set yok).
- Dinlenme sırasında OLED "gecen 12s" ve panel "Dinlenme (canlı)" kartı aynı anda sayar.

### 4. Wi-Fi (en riskli kısım)
Okul ağları cihazların birbirini görmesini çoğu zaman engeller (client isolation). Wi-Fi fiziksel kartta **henüz denenmedi**.
- **Hazırlık (demodan önce evde):** telefon hotspot'u (2.4 GHz), PC ve ESP32 aynı hotspot'ta. `BASLA_48_SAAT.md` bölüm 4.
- **Wi-Fi'nin gerçekten kablosuz olduğunu göstermek:** USB köprüsünü (`usb_bridge.py`) **kapat**. Kartı powerbank ile besle (ya da USB kablosu sadece güç için takılı kalsın, köprü kapalı). Seti seri komut yerine **joystick ile** başlat/durdur. Panelde satır yine geliyorsa veri Wi-Fi'den gelmiştir. Joystick bu yüzden önemli: bilgisayara hiç komut göndermeden set yapılabiliyor.
- Wi-Fi'den gelen kayıt her zaman `bench` olarak işaretlenir.
- **B planı:** Çalışmazsa 30 sn içinde USB köprüsüne dön ve şunu söyle: "Wi-Fi isteğe bağlı kanal, USB yedek kanal; mimaride ikisi de var, burada ağ izolasyonu nedeniyle USB ile gösteriyoruz."

### 5. Yapay zekâ tahmininin anlamı
Tek bir yüzde ("%71") neyi gösterdiği belirsiz, rastgele sayı gibi görünebilir.
- **Ne tahmin ediyor:** "Bu kullanıcı, bu hedef ve bu dinlenmeyle **bir sonraki seti** tamamlar mı?" Girdi: önceki setler (son set, son 3 ortalama, son 3 başarı oranı), planlanan hedef, dinlenme, set numarası. Mevcut setin sonucu modele **girmez** (sızıntı yok).
- **Demo 1, model girdilere tepki veriyor:** Kullanıcı D00, barfiks, set 2, dinlenme 90. Hedef **6 → 14**: skor belirgin düşer (bizim denemede %71 → %40). Hedef 8 iken dinlenme **30 → 180**: skor artar (%52 → %77). Model mantıklı yönde tepki veriyor. Ara değerlerde küçük dalgalanma olabilir (Random Forest basamaklı çalışır); bunu saklamayın.
- **Demo 2, model şanstan iyi mi:** "Model değerlendirme" bölümü. Test kullanıcıları eğitimde **hiç görülmemiş** kişiler. Baseline (herkese aynı oranı veren model) balanced accuracy %50. Random Forest bizim çalıştırmada barfiks ~%64, hang ~%70. Confusion matrix'te doğru/yanlış tahmin sayıları görünür.
- **Söylenecek cümle:** "Bu bir başarı skoru, kalibre edilmiş olasılık ya da antrenman reçetesi değil; sentetik veriyle eğitildi."

### 6. Sentetik veri
Hoca "bu veriler nereden geldi, gerçek mi?" diye sorabilir.
- **Açıkça söyle:** 576 set, 12 sanal kullanıcı, `ai/generate_demo.py` ile **bizim ürettiğimiz** veri. Gerçek sporcu verisi 2 günde etik ve yeterli şekilde toplanamaz.
- **Kanıt:** Panelde rozet **SENTETİK**, kaynak sayaçları ayrı (Masaüstü / Gerçek / Sentetik). Masaüstü karton kayıtları ve sentetik veri **karışmaz**: model yalnızca seçilen kaynakla eğitilir, karışık veri verilirse hata verir (`tests/test_app.py` bunu test eder).
- Masaüstü (karton) kayıtları gerçek sporcu ölçümü değildir, `bench` olarak kaydedilir.

### 7. RFID
- **Demo:** Kayıtlı kartı okut: OLED'de isim, panelde "Kullanıcı (RFID)". **Kayıtsız** anahtarlığı okut: terminal "unknown card", set reddedilir. İki farklı kartla iki set yap, tabloda farklı kullanıcılara yazılır.

## 5 dakikalık akış (önerilen sıra)
1. Panel açık, kayıt sayaçları ve SENTETİK rozeti (veri kaynağı ayrımı). *30 sn*
2. Cetvelle mesafe: OLED = terminal = panel. *30 sn*
3. RFID kartı okut, isim OLED'de. Joystick ile hedef 3 tekrar, dinlenme planı 60 sn, SET BAŞLAT. *45 sn*
4. 3 tekrar (hoca yapabilir), butonla STOP. Tablo + SQLite sorgusu. *60 sn*
5. Kronometreyle dinlenme (~25 sn), butonla set 2. Tabloda "ölçüldü ≈ 25". *45 sn*
6. HANG: kronometreyle 5 sn yakın tutuş. *30 sn*
7. AI: hedef 6 → 14 skor değişimi, metrikler + baseline + confusion matrix. *60 sn*
8. (Hazırsa) Wi-Fi: köprüyü kapat, joystickle set, panelde satır. Olmazsa B planı.

## Demodan önce kontrol listesi
- [ ] Kart revizyonu doğrulandı (v1 / ESP32-WROVER-E). HC-SR04 Echo hattında 1k/2k bölücü var.
- [ ] Joystick ve OLED **3V3**'te, RC522 **3V3**'te.
- [ ] Arduino Serial Monitor **kapalı** (açıkken `usb_bridge.py` portu açamaz).
- [ ] `CAL` değerleri masadaki düzene göre ayarlandı (ör. `CAL 25 40`), kartonla 5 tekrar denendi.
- [ ] Demo için yeni bir `SESSION` kodu (eski kayıtlarla karışmasın, set 1'den başlasın).
- [ ] Kayıtlı ve kayıtsız RFID kartı hazır. Telefonda kronometre açık.
- [ ] `app.py --demo` çalışıyor, panelde metrikler görünüyor.
- [ ] Wi-Fi denenecekse hotspot açık, `wifi_config.h` hazır; denenmeyecekse `ENABLE_WIFI 0`.

## Söylememiz gerekenler (dürüstlük)
- Masadaki hareket **simülasyon**; gerçek sporcu ölçümü değil.
- Hangboard süresi **pozisyon vekil ölçümü**; yük ölçülmüyor. İnsan ağırlığı taşıyan düzenek yok.
- AI **sentetik veriyle** eğitildi; skor antrenman önerisi değil.
- Fiziksel olarak test edilmemiş kısımları (ör. Wi-Fi) "denedik, çalıştı" diye sunmayın; demo öncesi kartta denediklerinizi bu listeden çıkarın.
