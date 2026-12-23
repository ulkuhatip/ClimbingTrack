# Hedef önerisi protokolü: OLED, joystick ve buzzer tarafı için

> **Güncel akış `PROG` komutudur.** AI önerisi antrenmandan (RFID çıkışından) sonra hazırlanır; antrenör web panelinde
> (Antrenman Programları) düzenleyip onaylar; program sporcunun bir sonraki RFID girişinde `PROG <istasyon> <sporcu> <program>
> hareket:set:hedef:dinlenme ...` ile cihaza iner ve OLED'deki HEDEF listesini doldurur (ayrıntı: [PROTOKOL.md](PROTOKOL.md)).
> Aşağıdaki `OFFER` / `APPLY` akışı (sporcunun cihazda onayladığı öneri) **önceki akıştır**: backend ve `plan_link.h` geriye dönük
> uyum için korunur ve testleri çalışır, ancak yeni OLED arayüzü bu önerileri artık ekranda göstermez.

Bu belge, OLED/joystick/buzzer arayüzünü geliştiren ekip arkadaşı içindir. Backend ve cihaz tarafındaki mesajlaşma hazırdır. **Senin yapacağın: öneriyi ekranda göstermek ve joystick cevabını iki fonksiyonla iletmek.** JSON veya seri port ile uğraşman gerekmez.

> Durum: gerçek firmware kaynağı bilgisayarda taklit Arduino ile backend'e karşı test edildi (`tests/test_plan_link.py`). **Gerçek ESP32'de, gerçek USB/Wi-Fi üzerinde henüz denenmedi.**

## 1. Hazır olan ve sana kalan
| Hazır (`plan_link.h` ve `climbtrack_duo.ino` içinde 3 satır) | Sana kalan |
|---|---|
| Komutları okuma, doğrulama, cevap ve tekrar gönderme | Öneri ekranının tasarımı |
| Onaylanan hedefi ve dinlenmeyi sonraki sete aktarma | Joystick ile kabul / red |
| Set sürerken gelen hedefi bekletme | İstersen yeni öneri sesi |

`config.h` (pinler) ve `joystick.h` değişmedi. `ui.h` ve `buzzer.h` sonradan yeni HEDEF / CIKIS arayüzü için yeniden düzenlendi (öneri ekranı yok).

`.ino` dosyanın kendi sürümünle çalışıyorsan şu üç satırın bulunduğundan emin ol:
```cpp
#include "plan_link.h"            // ui.h'den ÖNCE
if(planCommand(line))return;      // command() içinde, diğer komutlardan önce
planLoop(now);                    // loop() içinde, netPollCommand satırından sonra
```

## 2. Firmware fonksiyonları
`idx`: 0 = İstasyon 1, 1 = İstasyon 2. Hiçbiri bloklamaz.

| Fonksiyon | Anlamı |
|---|---|
| `const PlanOffer* planOffer(idx)` | Gösterilecek ve cevap bekleyen öneri. Yoksa `nullptr` |
| `bool planAccept(idx)` | Sporcu kabul etti. `true`: cevap gönderildi. Öneri yoksa veya cevap verilmişse `false` |
| `bool planReject(idx)` | Sporcu reddetti |
| `bool planWaiting(idx)` | Cevap verildi, bilgisayarın onayı bekleniyor ("Bekleyin" yazılabilir) |

`PlanOffer` alanları: `id`, `user` (ör. `U01`), `ex` (`exLabel(o->ex)` ile yazdır), `target` (`exIsReps(o->ex)` doğruysa tekrar, değilse sn), `rest` (sn), `setNo`, `setTotal`, `kind` (`'P'` yeni program, `'C'` hedef değişikliği).

- `'P'` için ekrandaki hedef programın ilk setidir, `setTotal` programdaki bütün setlerin sayısıdır. Kabul, programın tamamını onaylar; ayrıntılar web panelindedir.
- `'C'` için `setNo/setTotal` o egzersizin set sırasıdır. Kabul, o egzersizin kalan setlerindeki yeni hedefleri onaylar. Red, eski hedefi korur.
- Hedefi arayüzden **sen değiştirme** (`st[i].target` yazma). Hedef, cevap SQLite'a kaydedildikten sonra gelen `APPLY` ile kendiliğinden değişir.

## 3. Örnek arayüz kodu
Tasarım sana ait. Aşağıdaki, `ui.h` içindeki mevcut yapıya oturan en küçük örnektir (bilgisayarda derlenip denendi).

`update()` içinde, `if(inMenu) drawMenu(now);` satırının yerine:
```cpp
if(inMenu) drawMenu(now);
else if(planOffer(sel)) drawOffer(*planOffer(sel));
```
`Ui` içine yeni fonksiyon:
```cpp
void drawOffer(const PlanOffer& o){
  char b[32];
  snprintf(b,sizeof b,"IST%u %.8s",sel+1,o.user);                                    line(b,0,0);
  line(o.kind=='P'?"YENI PROGRAM":"YENI HEDEF",0,11);
  snprintf(b,sizeof b,"%s %.0f %s",exLabel(o.ex),o.target,exIsReps(o.ex)?"tkr":"sn"); line(b,0,23);
  snprintf(b,sizeof b,"Dinl. %.0f sn  %u/%u",o.rest,o.setNo,o.setTotal);              line(b,0,34);
  line("SAG:kabul  SOL:red",0,52);
}
```
`onJoy()` içinde, `lastInput=now;` satırından hemen sonra:
```cpp
if(!inMenu&&planOffer(sel)&&(e==JOY_RIGHT||e==JOY_LEFT)){
  if(e==JOY_RIGHT)planAccept(sel); else planReject(sel);
  say("Gonderildi",now); return;
}
```
Bu örnekte öneri açıkken sağ/sol istasyon değiştirmez. Diğer istasyona geçmek gerekiyorsa farklı bir tuş düzeni seç.

Yeni öneri sesi için `static uint32_t lastOffer[2]` tut, `planOffer(i)->id` değiştiğinde bir kez `bz.play(...)` çağır.

**Arayüz hazır olmadan denemek:** köprü terminaline `PLANYES 1` (İstasyon 1 kabul) veya `PLANNO 1` (red) yaz. Sporcu web panelinden de cevap verebilir.

## 4. Akış
```
Panel: program oluşturulur
PC    -> OFFER 12 1 U01 pushup 11 105 1 3 P
ESP32 -> offer_ack            (cihaz öneriyi aldı)
         [ekran + joystick: planOffer / planAccept]
ESP32 -> offer_reply accept
PC       karar SQLite'a yazılır
PC    -> APPLY 12 1 U01 pushup 11 105
ESP32 -> target_applied       (sonraki setin hedefi 11)
         [sporcu seti yapar]
ESP32 -> set                  (normal set mesajı)
PC       hedef tuttu   -> sıradaki onaylı hedef için APPLY 13 …
         hedef tutmadı -> yeniden hesap, OFFER 13 … C  (sporcu yeniden karar verir)
```

## 5. Mesaj biçimleri
### PC → ESP32 (tek satır ASCII, `\n` ile biter)
| Komut | Alanlar |
|---|---|
| `OFFER <id> <ist> <user> <ex> <hedef> <dinlenme> <set> <toplam> <P\|C>` | Onay bekleyen öneri |
| `APPLY <id> <ist> <user> <ex> <hedef> <dinlenme>` | Onaylanmış hedef, sonraki set için uygula |
| `OFFERCANCEL <id> <ist>` | Öneri geçersiz (red, iptal veya webden cevaplandı), ekrandan kaldır |

`ist` 1/2 · `ex` `pushup|squat|plank|hang` · hedef tekrar veya sn · dinlenme sn.

### ESP32 → PC (tek satır JSON)
```json
{"type":"offer_ack","offer_id":12,"station_id":1,"boot":"4567","user_id":"U01","exercise":"pushup","ok":true,"msg":""}
{"type":"offer_reply","offer_id":12,"station_id":1,"boot":"4567","user_id":"U01","exercise":"pushup","decision":"accept"}
{"type":"target_applied","offer_id":12,"station_id":1,"boot":"4567","user_id":"U01","exercise":"pushup","target":11.0,"rest_s":105,"ok":true,"msg":""}
{"type":"offer_cancelled","offer_id":12,"station_id":1,"boot":"4567"}
```
- `decision`: `accept` veya `reject`.
- `ok:false` nedenleri (`msg`): `user not at station`, `bad target`, `bad rest`. `target_applied` için `queued`: set sürüyor, bitince uygulanıp `ok:true` gönderilir.
- `boot`: her açılışta değişen kimlik. PC, yeniden başlayan cihaza bekleyen öneriyi/hedefi tekrar gönderir.

## 6. Kurallar
- **USB ve Wi-Fi aynıdır.** Komutlar, canlı ölçüm mesajının cevabıyla gelir; USB'de `usb_bridge.py` porta yazar, Wi-Fi'de `/api/ingest` cevabındaki `commands` listesindedir.
- PC onay gelene kadar komutu 2 sn arayla en fazla 10 kez gönderir. Sonra panelde "cihaz yanıt vermedi" görünür; "Cihaza yeniden gönder" düğmesi yeniden başlatır.
- ESP32, `offer_reply` mesajını PC cevap verene kadar 3 sn arayla tekrarlar. Aynı komutun tekrar gelmesi zararsızdır.
- PC, istasyon, kullanıcı veya egzersizi öneriyle uyuşmayan cevabı reddeder. Onaysız hedef için gelen `target_applied` da reddedilir.
- Öneri yalnızca o sporcu o istasyondayken gönderilir. Sporcu değişirse cihaz eski öneriyi siler.
- Set sürerken hedef değişmez.
- Karar webden verilirse cihaza `APPLY` veya `OFFERCANCEL` gelir, `planOffer()` kendiliğinden `nullptr` olur.

## 7. Gerçek kartta yapılacak deneme
1. Firmware'i yükle, `python app.py --demo` ve `python usb_bridge.py --port COM3 --source bench --quiet` çalıştır.
2. U01 kartını İstasyon 1'e okut. Panelde Training Plans → Masaüstü sensör testi, U01, İstasyon 1 → program oluştur.
3. Köprü terminalinde `PLAN: offer … shown on device` görünmeli. Ekrandan (veya `PLANYES 1` ile) kabul et.
4. OLED menüsünde hedef yeni değer olmalı, panelde "cihaza aktarıldı" yazmalı.
5. Hedefin altında bir set bitir: yeni öneri gelmeli. Reddet: eski hedef kalmalı.
6. Aynı akışı Wi-Fi ile ve öneri beklerken kartı resetleyerek tekrarla.
