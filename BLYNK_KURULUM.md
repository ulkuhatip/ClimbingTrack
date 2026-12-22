# Blynk Cloud entegrasyonu (isteğe bağlı, varsayılan KAPALI)

ClimbTrack'in Python sunucusu, iki istasyonun güncel durumunu Blynk Cloud'a gönderebilir; böylece antrenör verileri Blynk web panelinden ve Blynk IoT mobil uygulamasından izleyebilir.

- Veriler **PC'deki Python sunucusundan** gönderilir (Blynk HTTPS Device API, *batch update*). ESP32 firmware'i değişmedi ve Blynk'e doğrudan bağlanmaz.
- Asıl sistem (panel, SQLite, AI, USB/Wi-Fi ölçüm) Blynk olmadan aynen çalışır. Blynk'e ulaşılamazsa yalnızca Blynk güncellemesi durur.
- **Test durumu:** entegrasyon yalnızca bilgisayarda çalışan **sahte (mock) bir Blynk sunucusuyla** test edildi (`tests/test_blynk.py`). Gerçek Blynk Cloud bağlantısı ve Blynk panelleri **denenmedi**; ilk gerçek bağlantıyı aşağıdaki adımlarla siz doğrulamalısınız.

## 1. Ne gönderilir, ne gönderilmez
| Pin | İçerik | Tür | Geçersiz / eski veri |
|---|---|---|---|
| V0 | İstasyon 1 egzersiz (Şınav, Squat, Plank, Hangboard) | String | `-` |
| V1 | İstasyon 1 anlık mesafe (cm) | Double | `-1` |
| V2 | İstasyon 1 tekrar (şınav/squat) veya en uzun pozisyon süresi (sn, plank/hang); set yoksa 0 | Double | `-1` |
| V3 | İstasyon 1 hedef (tekrar veya sn) | Double | `-1` |
| V4 | İstasyon 1 durum | String | `BAĞLANTI YOK` / `SENSÖR YOK` |
| V5–V9 | İstasyon 2, aynı sırayla | | |

Durum değerleri: `SET SÜRÜYOR`, `BAŞLANGIÇ POZ.`, `DİNLENME`, `HAZIR`, `BOŞ`, `SENSÖR YOK`, `BAĞLANTI YOK`.

Eski ve geçersiz verinin gösterilmesi:
- İstasyondan **2.5 sn'den uzun süredir** canlı mesaj gelmediyse veya USB köprüsü kapandıysa, o istasyonun bütün sayıları `-1`, egzersiz `-`, durum `BAĞLANTI YOK` olarak gönderilir.
- Sensör geçerli ölçüm vermiyorsa (yankı yok, 2–400 cm dışında) mesafe `-1`, durum `SENSÖR YOK` olur.
- **`-1` her zaman "geçerli değer yok" demektir.** Bu yüzden sayısal datastream'lerin en küçük değeri `-1` olmalı (bölüm 3).
- Sunucu normal kapatılınca (Ctrl+C) iki istasyon Blynk'te `BAĞLANTI YOK` yapılır. PC aniden kapanırsa veya internet koparsa, Blynk son gönderilen değerleri göstermeye devam eder: canlı izlemede V4/V9 durumunu ve son güncelleme zamanını kontrol edin.

**Gönderilmeyenler:** RFID kart kimlikleri, sporcu kodu ve adı, parolalar, oturum bilgileri, set geçmişi, AI sonuçları. Yalnızca yukarıdaki 10 pin gönderilir (test bunu doğrular).

## 2. Blynk hesabı
1. https://blynk.cloud adresinde ücretsiz hesap açın ve Blynk.Console'a girin.
2. Tarayıcı adres çubuğundaki sunucu adını not edin (örnek: `fra1.blynk.cloud`, `ny3.blynk.cloud`, `blynk.cloud`). Bu `BLYNK_SERVER` değeridir. Hesabınızın bölgesine ait sunucuyu kullanın.

## 3. Device Template ve Datastream'ler
1. **Developer Zone → My Templates → + New Template**
   - Name: `ClimbTrack`
   - Hardware: `ESP32` (veriler PC'den HTTP ile gelir; seçim yalnızca etikettir)
   - Connection Type: `WiFi`
2. Şablonda **Datastreams → + New Datastream → Virtual Pin**; aşağıdaki 10 datastream'i oluşturun:

| Pin | Name (öneri) | Data Type | Units | Min | Max | Decimals |
|---|---|---|---|---|---|---|
| V0 | Ist1 Egzersiz | String | – | – | – | – |
| V1 | Ist1 Mesafe | Double | cm | -1 | 400 | #.# |
| V2 | Ist1 Tekrar-Sure | Double | – | -1 | 1000 | #.# |
| V3 | Ist1 Hedef | Double | – | -1 | 1000 | #.# |
| V4 | Ist1 Durum | String | – | – | – | – |
| V5 | Ist2 Egzersiz | String | – | – | – | – |
| V6 | Ist2 Mesafe | Double | cm | -1 | 400 | #.# |
| V7 | Ist2 Tekrar-Sure | Double | – | -1 | 1000 | #.# |
| V8 | Ist2 Hedef | Double | – | -1 | 1000 | #.# |
| V9 | Ist2 Durum | String | – | – | – | – |

   Min değerini `-1` yapmayı unutmayın; aksi halde "geçersiz" işareti doğru görünmeyebilir veya istek reddedilebilir. Mesafe grafiği isterseniz V1/V6 için datastream ayarlarındaki geçmiş verisi (history) seçeneğini açık bırakın.
3. **Save** ile şablonu kaydedin.

## 4. Web dashboard
1. Şablonda **Web Dashboard** sekmesi → **Edit**.
2. Önerilen widget'lar (her biri için ⚙ → Datastream seçin):
   - **Label** veya **Value Display**: V0, V4 (İstasyon 1) ve V5, V9 (İstasyon 2): egzersiz ve durum
   - **Gauge**: V1 ve V6 (mesafe, 0–400 cm). `-1` "ölçüm yok" demektir; durum etiketini gaugenin yanına koyun
   - **Value Display**: V2/V7 (tekrar veya sn) ve V3/V8 (hedef)
   - **Chart (SuperChart)**: V1 ve V6 mesafe geçmişi (15 sn aralıklarla, yalnızca değiştikçe gelir; ani hareket ayrıntısı için ClimbTrack panelindeki 20 sn grafiği ve replay kullanılır)
3. İki istasyonu iki sütun halinde yerleştirin, **Save**.

## 5. Cihaz (Device) ve Auth Token
1. **Devices → + New Device → From template → ClimbTrack** → cihaz adı `ClimbTrack PC` → **Create**.
2. Cihazın **Device Info** sekmesinde `BLYNK_AUTH_TOKEN` değerini kopyalayın.
3. **Token'ı hiçbir dosyaya yazmayın, GitHub'a yüklemeyin, ekran görüntüsünde paylaşmayın.** Token sızarsa Blynk.Console'da cihaz ayarlarından token'ı yenileyin veya cihazı silip yeniden oluşturun.

## 6. Mobil dashboard (Blynk IoT uygulaması)
1. Telefona **Blynk IoT** uygulamasını kurun, aynı hesapla girin.
2. `ClimbTrack PC` cihazını açın → sağ üstteki anahtar simgesiyle düzenleme moduna geçin (Developer Mode açık olmalı).
3. **+** ile widget ekleyin: Labeled Value (V0, V4, V5, V9), Gauge (V1, V6), Value Display (V2, V3, V7, V8). Her widget'ın ayarından datastream'i seçin.
4. Düzenlemeden çıkın. Mobil düzen şablona kaydedilir; aynı şablondaki cihazlarda da görünür.

## 7. ClimbTrack'te açma
PowerShell (her yeni terminalde yeniden girilir, dosyaya kaydedilmez):
```powershell
.venv\Scripts\Activate.ps1
$env:BLYNK_AUTH_TOKEN = "<Device Info'daki token>"
$env:BLYNK_SERVER = "fra1.blynk.cloud"      # kendi sunucunuz; yazılmazsa blynk.cloud
$env:BLYNK_INTERVAL_S = "15"                # isteğe bağlı; en az 5, varsayılan 15

python blynk_bridge.py --dry-run            # ağ yok: gönderilecek V0-V9 değerlerini gösterir
python blynk_bridge.py --once               # tek gerçek istek: "sent" ve ok_requests 1 görmelisiniz
python app.py --demo --blynk                # panel + arka planda Blynk güncellemesi
```
- Başlangıçta `Blynk bridge on: https://fra1.blynk.cloud, every 15 s` yazar. Token yoksa `Blynk off: BLYNK_AUTH_TOKEN is not set.` yazar ve sistem Blynk'siz çalışır.
- `--blynk` yerine `$env:CLIMBTRACK_BLYNK = "1"` da kullanılabilir. İkisi de yoksa entegrasyon **kapalıdır**.
- Durum (yalnızca antrenör/PC): http://127.0.0.1:8000/api/blynk → `requests`, `ok_requests`, `skipped_unchanged`, `last_error`, `last_values`. Token bu çıktıda yer almaz.
- `usb_bridge.py` her zamanki gibi ayrı terminalde çalışır; Blynk köprüsü onun SQLite'a yazdığı canlı durumu okur.

Değerleri isterseniz yerel bir `.env` dosyasında not edebilirsiniz; `.env` ve `*.env` `.gitignore` içindedir. ClimbTrack bu dosyayı otomatik okumaz; değerleri terminalde ortam değişkeni olarak verin.

## 8. İstek sayısı ve sınırlar
- Her aralıkta (varsayılan 15 sn) **en fazla bir** HTTPS isteği yapılır ve yalnızca **değişen pinler** gönderilir. Hiçbir şey değişmediyse istek yapılmaz.
- Hata olursa bekleme süresi ikiye katlanır (15 → 30 → 60 … en fazla 5 dk), bağlantı düzelince normale döner; gönderilemeyen değişiklikler sonraki istekte gider.
- İstek 5 sn'de yanıt almazsa iptal edilir. Bütün işlem ayrı bir arka plan iş parçacığında çalışır; panel, USB köprüsü ve ölçümler beklemez.
- Blynk planınızın mesaj/istek sınırlarını Blynk.Console'dan kontrol edin; aralığı gereksiz yere düşürmeyin.

## 9. Sorun giderme
| Belirti (`/api/blynk` → `last_error`) | Neden / çözüm |
|---|---|
| `HTTP 400 (token or datastream rejected)` / `401` / `403` | Token yanlış, cihaz silinmiş, sunucu bölgesi yanlış veya bir datastream eksik / aralık dışında (Min `-1` mi?) |
| `URLError`, `TimeoutError`, `gaierror` | İnternet yok, `BLYNK_SERVER` yanlış yazılmış, okul ağı engelliyor |
| Değerler hiç değişmiyor | İstasyon bağlı değilse durum `BAĞLANTI YOK` ve sayılar `-1` kalır (doğru davranış). USB köprüsünü kontrol edin |
| `BLYNK_SERVER must use https` | Sunucu adresini `http://` olmadan veya `https://` ile yazın |

## 10. Dosyalar
| Dosya | Görev |
|---|---|
| `blynk_bridge.py` | Blynk köprüsü: pin eşleşmesi, geçerlilik kuralları, batch update, arka plan iş parçacığı |
| `app.py` | `--blynk` bayrağı, `/api/blynk` durum uç noktası (antrenör) |
| `tests/test_blynk.py` | Mock Blynk sunucusuyla testler (gerçek buluta bağlanmaz) |
