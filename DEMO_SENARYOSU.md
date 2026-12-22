# Sınıf demosu senaryosu (iki istasyon, ~8 dakika)

Kural: her iddia en az iki yerde görünür (OLED, panel, köprü terminali, cetvel, kronometre). Masadaki hareket **simülasyondur**, gerçek sporcu ölçümü değildir. Kayıtlar `bench` kaynağıyla tutulur.

## Hazırlık (demodan önce)
- [ ] Kart baskısı kontrol edildi (Deneyap Kart / 1A, v1, WROVER-E). Her iki Echo hattında 1k/2k bölücü var, çıkış ≤ 3.4 V ölçüldü.
- [ ] `python run_tests.py` → ALL PASSED. `python users.py seed-team` yapıldı (isimler: `python users.py add 62685B51 U01 "Ayşe"`).
- [ ] İstasyon 1: sensör masada yukarı bakıyor (şınav). İstasyon 2: ~1 m uzakta, yukarı bakıyor (plank). Sensörler birbirine bakmıyor.
- [ ] Kalibrasyon menüden "bas=ölç" ile yapıldı ve 5 hareketle denendi. Kartonlar hazır.
- [ ] Arduino Serial Monitor **kapalı**. `python app.py --demo` ve `python usb_bridge.py --port COMx --source bench --quiet` açık.
- [ ] `python accounts.py setup --demo-athlete P00` yapıldı, parolalar not alındı, girişler denendi.
- [ ] Yeni seans: her istasyonda kartı yeniden okutmak yeni seans açar (eski kayıtlarla karışmaz).
- [ ] Telefon kronometresi, cetvel. Wi-Fi denenecekse hotspot açık, `wifi_config.h` hazır.

## Akış
| # | Ne gösterilir | Nasıl | Kanıt |
|---|---|---|---|
| 1 | Sistem ve dürüstlük notu | Model Lab → "Ölçüm ve model sınırları": "sensör verisine dayalı görselleştirme, iskelet takibi değil; tek sensör eklem açısı/form/yük ölçmez" | Panel |
| 2 | Sensörler gerçekten ölçüyor | Kartonu İst.1 üstünde 20 / 30 cm'ye koy, cetvelle. Sonra İst.2 | OLED alt satır = Live Training mesafe grafiğinin sağ üstündeki cm değeri = cetvel; şeritte "Bağlı · USB" ve ölçüm/sn |
| 3 | İlk sporcu, İst.1 | Joystick SOL → İst.1 seçili → kart 1 okut. Menü: şınav, hedef 5 → SET BAŞLAT | OLED başlığı U01, panel kullanıcı kimliği, köprü "RFID: … -> U01 (station 1)" |
| 4 | Aynı sporcu iki istasyonda olamaz | Joystick SAĞ → İst.2 seçili → **kart 1'i** okut | OLED "U01 IST1'de aktif", hata sesi; İst.2 boş kalır |
| 5 | İkinci sporcu, eş zamanlı iki set | İst.2 seçiliyken kart 2 okut. Menü: plank, hedef 20 sn → SET BAŞLAT | Panelde iki 3D model aynı anda, ayrı kullanıcı ve sayaçlar |
| 6 | Tekrar sayımı, tam/yarım | Hoca kartonu kendisi indirip kaldırsın: 3 tam + 1 yarım (25 cm) + küçük titreme | OLED büyük sayı + "y1", bip, panel "Tekrar 3", altında "+ 1 yarım". Titreme sayılmaz |
| 7 | Menü ölçümü durdurmaz | İst.1 hareket ederken joystick ile İst.2 menüsünde gezin | İst.1 sayacı artmaya devam eder |
| 8 | Geçersiz ölçüm sayılmaz | Sensörü elle kapat / çok uzağa tut | "SENSOR YOK", panelde model donar + "SENSÖR YANITI YOK", sayaç artmaz |
| 9 | Plank süresi | Kartonu bantta tut, hoca kronometre tutsun; 2 sn çek, geri koy | "Pozisyonda şu an · en uzun", kopma sayısı; fark < 0.3 sn beklenir |
| 10 | Set sonu, SQLite | Menüden SET BITIR (İst.1), seri komutla `S2 STOP` | Athletes → Antrenman kayıtları tablosu: istasyon sütunu, tempo, mesafe aralığı, tutarlılık. Ayrı terminalde: `python -c "import db;[print(r) for r in db.station_sets('bench',None,4)]"` |
| 11 | Gerçek dinlenme | STOP'tan ~25 sn sonra İst.1'de yeniden START | OLED "DIN" sayacı, tablo "Dinlenme ≈ 25" (yıldızsız = ölçüldü) |
| 12 | Replay | Athletes → Antrenman replay → son İst.1 seti → Oynat | 3D model aynı hareketi tekrarlar, mesafe-zaman grafiğinde oynatma çizgisi, kalibrasyon çizgileri |
| 13 | AI | Model: sentetik demo. Kullanıcı D01, plank, hedef 20→60: skor düşer. Hedef önerisi: sınır 20–60, ±%15 | Skor değişimi, adaylar grafiği; öneri sınır dışına çıkmaz. Metrikler + baseline + confusion matrix |
| 14 | (Hazırsa) Wi-Fi | Köprüyü kapat, joystickle set yap | Panelde kanal "WIFI", satır tabloya gelir. Olmazsa: "USB yedek kanal" de, köprüye dön |
| 15 | (Hazırsa) Antrenör telefonu | `python app.py --lan`, telefonda `/login`, antrenör hesabı | Telefon paneli izler; "Modeli eğit" görünmez |
| 16 | Kişisel program ve roller | `p00` ile gir: AI programı, kabul et. Sonra antrenör → Training Plans. U01 için "Masaüstü sensör testi" programı, köprüde `PLANYES 1` ile kabul (OLED arayüzü hazırsa joystick) | Onay kaydı, hedefin cihaza aktarılması; hedef tutmayınca yeni öneri. "P00 sentetik, U01 planı kural tabanlı" deyin |

## Söylenecek cümleler
- "Ölçtüğümüz tek şey sensör ile en yakın yüzey arasındaki mesafe. Tam/yarım tekrar bu mesafenin kalibre ettiğimiz aralığa oranı. Eklem açısı veya form değil."
- "Hangboard'da ölçtüğümüz sporcunun belirli bir mesafe bandında bulunması. Asılı olduğunu ya da yükü kanıtlamaz; salonda gözlemle doğrulanmalı."
- "3D model sadece ölçülen mesafe ve kalibrasyonla hareket ediyor; bağlantı kesilince duruyor."
- "AI skoru sentetik veriyle eğitildi; kalibre olasılık veya antrenman reçetesi değil. Öneri sadece kullanıcının girdiği sınırlar içinde."
- "İkinci model gerçek sensör setleriyle eğitilir; etiketli veri azsa eğitmeyi reddeder."

## Donanımsız açılış (isteğe bağlı, 1 dk)
Live Training → **Demo modunu başlat** (veya `http://127.0.0.1:8000/?demo=1`). Sarı **SİMÜLASYON** etiketini gösterip söyleyin: "Bu iki sanal sporcu tarayıcıda üretiliyor; sensör verisi değil, veri tabanına yazılmıyor." Egzersiz listesinden şınav/squat/plank/hangboard animasyonlarını gösterin, sonra **Demoyu kapat** ile gerçek istasyonlara geçin. Üstteki bağlantı şeridi demo sırasında da gerçek istasyon durumunu gösterir.

## B planları
| Sorun | Çözüm |
|---|---|
| İkinci sensör NO_ECHO | `config.h` `ENABLE_STATION2 0`, tek istasyonla devam (sistem bunun için tasarlandı) |
| OLED yok | Firmware ekransız devam eder; panel ve köprü terminali yeter |
| RFID okumuyor | `S1 USER U01`, `S2 USER U02` seri komutları veya joystick "Kullanici" satırı |
| Wi-Fi | USB köprüsüne dön |
| ESP32 hiç bağlanmıyor | Demo modu ile panel, 3D animasyonlar ve AI Coach / Model Lab gösterilir; "donanım verisi değil" diye açıkça belirtin |
| Panel 3D açılmıyor (eski tarayıcı) | Sayaç kartları ve grafikler yine çalışır; Chrome/Edge güncel sürüm kullanın |
