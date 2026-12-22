# Sentetik plan verisi: simülasyon varsayımları

`data/demo_plan.csv` **insan verisi değildir**. `ai/generate_plan_demo.py` ile üretildi (tohum 7, her çalıştırmada aynı). Aşağıdaki bütün sayılar bizim seçtiğimiz varsayımlardır; bir araştırmadan veya ölçümden alınmadı.

## Neden ikinci bir sentetik dosya var
| Dosya | Sporcular | Kullanan model |
|---|---|---|
| `data/demo.csv` (değişmedi, 1152 set) | D00–D11 | Random Forest **Classifier**: hedefi tamamlama skoru (yardımcı) |
| `data/demo_plan.csv` (yeni, 3840 set) | P00–P39 | Random Forest **Regressor**: tahmini kapasite |

40 sporcu × 4 egzersiz × 6 seans × 4 set. Eski dosyada hareket ölçümleri olmadığı için yeni özellikler ayrı dosyaya kondu ve eski modelin sonuçları korundu.

## Yeni sütunlar
`full_reps`, `half_reps`, `rejected_reps`, `rep_time_mean_s` (tempo), `rom_mean_cm` (hareket mesafesi), `consistency` (0–100), `hold_breaks` (pozisyon kesintisi), `hold_stability_cm`. Adları ve birimleri firmware'in set mesajıyla aynıdır.

## Varsayımlar
| Konu | Varsayım |
|---|---|
| Başlangıç kapasitesi (medyan) | şınav 16, squat 20 tekrar; plank 60, hangboard 16 sn. Sporcular arası log-normal dağılım (σ 0,35–0,45) |
| Ortak form | Bir sporcunun dört egzersizdeki kapasitesi kısmen ortak bir kondisyon değişkenine bağlı |
| Gelişim | Seans başına ortalama %2,2 (σ %2,5). Bazı sporcular duraklar veya geriler |
| Günlük form | Seans başına yaklaşık ±%6 rastgele fark |
| Yorgunluk | Zorlanan her set sonraki kapasiteyi düşürür (egzersize göre katsayı 0,08–0,15; sporcuya göre 0,4–1,7 kat), en fazla %60 |
| Dinlenme | 45, 60, 90, 120 veya 150 sn. Yorgunluk üstel azalır, zaman sabiti sporcuya göre 50–130 sn |
| Hedef | Sporcunun kendisi hakkındaki tahmininin ±%15'i; tahmin sonuçlara göre güncellenir |
| Set sonu | Hedefe ulaşan sporcu yaklaşık yarı yarıya olasılıkla hedefte durur, yoksa sınırına kadar sürdürür |
| Teknik | Teknik düşük ve set zorlu ise daha çok yarım tekrar, daha kısa hareket mesafesi, daha düşük tutarlılık, daha çok kesinti |
| Ölçüm gürültüsü | Hareket mesafesinde yaklaşık 1 cm |
| Eksik veri | Setlerin %3'ünde hareket ölçümü yok (manuel kayıt gibi) |

## Modelde kullanımı
- **Çıktı:** sporcunun sonraki sette ulaşabileceği tahmini tekrar veya süre. Kesin performans veya güvenli yük değildir.
- **Girdiler:** önceki sonuç, son 3 set ortalaması, son 6 setin en iyisi, son 6 set hedef başarı oranı, planlanan dinlenme, son 3 dinlenmenin ortalaması, set numarası, gelişim trendi. Şınav/squat için ayrıca tam ve yarım tekrar oranı, hareket mesafesi, tempo, tutarlılık. Plank/hangboard için pozisyon kesintisi ve oynaması.
- Tahmin edilen setin kendi sonucu, hedefi ve hareket ölçümleri girdi **değildir** (`tests/test_planner.py` kontrol eder).
- Orman, sonucun sporcunun son 3 set ortalamasına oranını öğrenir; tahmin bu ortalamayla çarpılarak bulunur.

## Değerlendirme (28 eğitim, 12 test sporcusu; test sporcuları eğitimde yok)
| Egzersiz | RF MAE | RF RMSE | En iyi baseline* MAE | En iyi baseline RMSE | RF 5 katlı MAE | Baseline 5 katlı MAE |
|---|---|---|---|---|---|---|
| Şınav (tekrar) | 1,59 | 2,35 | 1,76 | 2,61 | 1,43 | 1,65 |
| Squat (tekrar) | 1,58 | 2,31 | 1,85 | 2,72 | 1,56 | 1,74 |
| Plank (sn) | 5,48 | 7,98 | 6,56 | 9,63 | 5,42 | 6,55 |
| Hangboard (sn) | 1,63 | 2,32 | 2,01 | 2,92 | 1,53 | 1,87 |

*Üç baseline var: genel ortalama, önceki setin sonucu, son 3 set ortalaması. En iyisi hepsinde son 3 set ortalamasıdır.

Model baseline'dan %10–19 daha az hata yapıyor. Bu yalnızca **bizim yazdığımız simülasyonun** kurallarını öğrenebildiğini gösterir; gerçek sporcuda aynı başarının kanıtı değildir.

## Gerçek veri
- Gerçek model yalnızca `sensor` ve `manual` kayıtlarla, ayrı eğitilir. `bench` ve `synthetic` karışırsa eğitim hata verir.
- Egzersiz başına en az 60 kullanılabilir set ve 6 sporcu yoksa model **kurulmaz**. Bir sporcu için ayrıca en az 5 geçmiş set gerekir.
- Model baseline'ı geçemezse planlamada kullanılmaz.
- Bu durumlarda plan, "Kural" etiketiyle sporcunun son 3 setinin ortancasını kullanır. Hiç geçmiş yoksa girilen en düşük hedefle başlar.

Yeniden üretme: `python ai/generate_plan_demo.py`, eğitim: `python ai/capacity_model.py train --mode demo`.
