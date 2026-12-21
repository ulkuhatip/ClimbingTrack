# Joystick menüsü ve gerçek dinlenme ölçümü

**Durum:** Kod yazıldı. Bilgisayarda gerçek `climbtrack.ino` taklit Arduino dosyalarıyla derlenip çalıştırıldı (`tests/firmware_sim.cpp`), testler geçti.
**Gerçek Deneyap Kart'a yüklenmedi, ESP32 derleyicisiyle derlenmedi, joystick fiziksel olarak denenmedi.** Joystick'in yönü (sağ/sol, yukarı/aşağı) modüle göre ters çıkabilir; aşağıdaki ayarla düzeltilir.

## Dosyalar
| Dosya | Görev |
|---|---|
| `firmware/climbtrack/joystick.h` | Joystick okumasını olaya çevirir (UP/DOWN/LEFT/RIGHT/PRESS), buton titreşim filtresi, sağ/sol basılı tutunca hızlı değişim. Ayrıca `RestClock`: gerçek dinlenme saati. |
| `firmware/climbtrack/menu.h` | OLED menüsü: Kullanıcı, Egzersiz, Hedef, Dinlenme planı, SET BAŞLAT. |
| `firmware/climbtrack/feedback.h` | Menüyü ve dinlenmede geçen süreyi OLED'e çizer. |
| `firmware/climbtrack/climbtrack.ino` | Joystick'i okur, START/STOP uygular, dinlenmeyi ölçer, seri porta yazar. |
| `db.py`, `usb_bridge.py`, `app.py`, `dashboard.html` | `rest_measured` sütunu, canlı dinlenme kartı, tabloda "Dinlenme türü". |
| `tests/joystick_test.cpp`, `tests/firmware_sim.cpp`, `tests/test_rest.py` | Yeni testler. |

## Bağlantı (güç kapalıyken)
Varsayım: Deneyap Kart v1 / 1A v1 (ESP32-WROVER-E), pinler `pins.h` ve `PIN_PLAN.md` ile aynı. v2 kartlarda GEÇERSİZ.

| Joystick pini | Kart | GPIO |
|---|---|---|
| GND | GND | - |
| +5V (VCC) | **3V3** | - |
| VRx | A4 | 32 |
| VRy | A5 | 33 |
| SW | DAC2 | 26 |

- Modülün üstünde "+5V" yazsa da **3V3'e bağlayın.** 5V verirseniz VRx/VRy 3.3V'u aşar, ESP32 girişi zarar görebilir.
- SW için direnç gerekmez, firmware dahili pull-up açar (`INPUT_PULLUP`).
- GPIO32/33 ADC1'dedir, Wi-Fi açıkken de çalışır.
- Joystick takılı değilse `climbtrack.ino` içinde `ENABLE_JOYSTICK 0` yapın; boş analog pinler rastgele menü hareketi üretebilir.

### Yön ayarı
Yükledikten sonra Serial Monitor'de joystick'i sağa itin: `JOY RIGHT` görmelisiniz. Ters ise `joystick.h` başında:
- sağ/sol ters → `JOY_INVERT_X 1`
- yukarı/aşağı ters → `JOY_INVERT_Y 1`
- sağa itince UP/DOWN geliyorsa → `JOY_SWAP_XY 1`
- Hiç itmeden olay geliyorsa orta nokta eşiğe yakın: `JOY_LOW`/`JOY_HIGH` (1000/3000) aralığını genişletin.

## Kullanım
Bekleme ekranında menü:
```
U01 BARFIKS SET1
>Kullanici U01
 Egzersiz  BARFIKS
 Hedef     5 tekrar
 Dinlenme  90 sn (plan)
 [ SET BASLAT ]
50.0 cm  IDLE
```
| Hareket | Bekleme / menü | Set sırasında | Dinlenme ekranında |
|---|---|---|---|
| Yukarı / aşağı | satır seç | yok sayılır | menüyü açar |
| Sağ / sol | değeri değiştir (basılı tutunca hızlanır) | yok sayılır | menüyü açar |
| Butona bas | sonraki satır; SET BAŞLAT satırında seti başlatır | **STOP** | **sonraki seti başlatır** |

- Kullanıcı: U01…U09. Joystick ile kullanıcı seçilirse önceki RFID kartı geçersiz olur (seri `USER` komutuyla aynı kural). RFID okutulursa menüde isim görünür.
- Egzersiz değişince hedef varsayılana döner (barfiks 5 tekrar, hang 10 sn).
- Dinlenme satırı **planlanan** süredir (geri sayım ve uyarı sesleri için), 15 sn adımla.
- Seri komutlar (`START`, `STOP`, `TARGET` ...) aynen çalışmaya devam eder; joystick yalnızca ek bir giriş yoludur.

Her joystick olayı seri porta yazılır, böylece OLED'de görünen her değişikliğin seri monitörde de kanıtı olur:
```
JOY RIGHT -> user=U02
JOY RIGHT -> target=6
JOY PRESS -> START
START set=2 user=U02 mode=pullup target=6 rest_before=47.4 s (measured)
```

## Gerçek dinlenme nasıl ölçülür
- **Tanım:** önceki setin STOP anı → bu setin START anı. ESP32'nin `millis()` saatiyle, saniyenin yüzde biri hassasiyetle.
- Set biter bitmez sayaç başlar. OLED dinlenme ekranında "gecen 34s", alt satırda "dinl 34s"; seri durum satırının sonunda ` rest=34.0`; panelde **"Dinlenme (canlı, ölçülen)"** kartı aynı anda sayar.
- START'ta seri port `rest_before=47.4 s (measured)` yazar. Set JSON'unda `"rest_before_s":47.36,"rest_measured":true` olur, SQLite'a bu değer kaydedilir. Panel tablosunda "Dinlenme türü: ölçüldü".
- **Seansın ilk seti:** önceki set yok. Plan değeri yazılır, `rest_measured:false`, panelde "plan". `SESSION` komutu veya başka bir kullanıcı seçmek sayacı sıfırlar (başkasının dinlenmesi size yazılmaz).
- Sentetik veride ve eski kayıtlarda bu bilgi yoktur, panelde "—".
- `rest_measured` ayrı bir sütundur. Model girdileri ve CSV şeması (`COLS`) değişmedi; model yine `rest_before_s` kullanır.
- Aynı oturumda kullanıcılar sırayla çalışıyorsa her kullanıcı için ayrı `SESSION` açın (set numarası seansa göre artar).

## Testler (bilgisayarda)
```powershell
.venv\Scripts\python.exe tests/test_rest.py
g++ -std=c++17 tests/joystick_test.cpp -o jt; ./jt
g++ -std=c++17 -Itests/stub -Ifirmware/climbtrack tests/firmware_sim.cpp -o sim; ./sim
```
`firmware_sim` gerçek eskizi çalıştırır: joystick ile kullanıcı/egzersiz/hedef/dinlenme ayarlar, joystick ile seti başlatır, sahte mesafe ile 3 tekrar yapar, butonla durdurur, 47 sn bekler, sonraki seti başlatır ve JSON'da ölçülen dinlenmenin ~47 sn olduğunu kontrol eder. Windows'ta g++ yoksa bu iki C++ testi atlanabilir; Python testleri yeterli kanıttır.

## Fiziksel olarak test edilmedi
- Joystick yönleri ve orta nokta değeri (modüle göre değişir).
- OLED'de 5 satırlık menünün okunabilirliği (5x7 font, 128x64).
- Joystick okumasının 80 ms ölçüm döngüsüne etkisi (iki `analogRead` ~20 µs, sorun beklenmez).
