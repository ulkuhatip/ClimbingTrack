# ESP32 ↔ PC mesaj protokolü

Arkadaşın kodu düz metin gönderiyordu (`REP #3 | minDist ...`, `SUMMARY,User 1,12,34.5`). Yeni firmware **satır başına bir JSON nesnesi** gönderir (USB 115200 baud). Wi-Fi'de aynı nesneler `{"type":"batch","messages":[...]}` içinde POST edilir. İkisini de `ingest.py` işler, yani iki kanal veri tabanına aynı şekilde yazar.

Her istasyon mesajında `station_id` (1/2) ve kullanıcı bilgisi (`user_id`, `rfid_uid`) bulunur.

## ESP32 → PC
| type | Ne zaman | SQLite | Önemli alanlar |
|---|---|---|---|
| `hello` | açılış | – | `fw`, `boot` (açılış kimliği), `stations`, `wifi`, `slot_ms` |
| `live` | istasyon başına 5 Hz | `live_state` (istasyon başına 1 satır) + `samples` | aşağıda |
| `set` | set bitince (STOP) | `sets` (yalnız `valid:true`) | aşağıda |
| `event` | kullanıcı atama, set başlangıcı | `live_state` | `event`: `user` / `start` |
| `rfid` | kart okununca | `live_state.rfid_uid` | `station_id` = OLED'de seçili istasyon, `uid` |
| `ack` | her komuta | – | `cmd`, `ok`, `msg` |
| `offer_ack`, `offer_reply`, `target_applied`, `offer_cancelled` | hedef önerisi | `target_offers`, `approvals` | [KOMUT_PROTOKOLU.md](KOMUT_PROTOKOLU.md) |
| `ui`, `info`, `error` | bilgi | – | |

**Anlık ölçüm ile tamamlanan set ayrıdır:** `live` hiçbir zaman `sets` tablosuna yazılmaz. Set kaydı yalnızca `set` mesajıyla oluşur.

### live (anlık ölçüm)
```json
{"type":"live","station_id":1,"seq":66,"ms":13200,"boot":"4567","user_id":"U01","rfid_uid":"62685B51","name":"User 1",
 "exercise":"pushup","session_id":"S1-4567-01","set_index":1,"state":"RUN","armed":true,
 "repetition_count":3,"half_reps":1,"target":3.0,"elapsed_time":11.4,"rest_time":null,"rest_plan":60,
 "hold_time":null,"hold_longest":0.0,"in_position":false,"distance":34.0,"sensor_ok":true,"cal":[32.0,18.0],
 "samples":[[12965,34.0],[13045,34.0],[13125,null]]}
```
- `state`: `IDLE` (set yok), `RUN` (set sürüyor), `REST` (set bitti, dinlenme sayıyor). `armed=false`: başlangıç konumu bekleniyor.
- `elapsed_time` set süresi, `rest_time` gerçek (ölçülen) dinlenme, `hold_time` şu anki kesintisiz pozisyon süresi.
- `samples`: son mesajdan beri yapılan **tüm** ölçümler `[ESP32 ms, cm]`, `null` = geçersiz. Replay bunları kullanır. `(station_id, boot, ms)` tekildir.
- `sensor_ok=false`: son 1 sn'de geçerli ölçüm yok. Panel 3D modeli durdurur.

### set (tamamlanan set)
```json
{"type":"set","station_id":1,"user_id":"U01","rfid_uid":"62685B51","session_id":"S1-4567-01","set_index":1,
 "exercise":"pushup","target":3.00,"actual":3.00,"rest_before_s":60.00,"rest_measured":false,"valid":true,
 "device_start_ms":1765,"device_end_ms":13250,"boot":"4567","cal":[32.0,18.0],
 "metrics":{"full_reps":3,"half_reps":1,"rejected_reps":0,"rep_time_mean_s":0.94,"rep_time_std_s":0.22,
   "down_time_mean_s":0.28,"up_time_mean_s":0.66,"rom_mean_cm":12.2,"rom_std_cm":3.0,"tempo_rpm":63.8,"consistency":75.8,
   "set_duration_s":11.48,"hold_total_s":0.00,"hold_longest_s":0.00,"hold_breaks":0,"hold_stability_cm":null,
   "invalid_ratio":0.035,"max_gap_ms":400,"gaps":0,"spikes":1},
 "reps":[[1040,320,14.0,1],[560,80,7.0,0]]}
```
- `actual`: şınav/squat = **tam** tekrar sayısı, plank/hang = en uzun kesintisiz pozisyon süresi (sn).
- `reps`: her tekrar `[süre ms, iniş ms, hareket mesafesi cm, tam=1/yarım=0]`.
- `consistency` (0–100): `100 × (1 − (CV(tekrar süresi) + CV(hareket mesafesi)) / 2)`. 2+ tekrar gerekir.
- `tempo_rpm`: 60 / ortalama tekrar süresi.
- `valid=false`: ölçümlerin %30'undan fazlası geçersiz ya da başlangıç konumu hiç doğrulanmadı → PC kaydetmez.
- Kayıt `(user_id, session_id, exercise, set_index, source)` ile tekildir. `session_id` istasyona özeldir (`S1-…`, `S2-…`) ve aynı kullanıcı iki istasyonda aynı anda olamaz. Böylece iki istasyonun kayıtları karışmaz.

## PC → ESP32 (komut satırları)
| Komut | Anlam |
|---|---|
| `S1 USER U03 [isim]` | İstasyon 1'e kullanıcı (yeni seans açılır) |
| `S1 LOGOUT` | İstasyonu boşalt |
| `S2 EX pushup\|squat\|plank\|hang` | Egzersiz |
| `S1 TARGET 12` / `S1 REST 60` | Hedef (tekrar veya sn) / planlanan dinlenme |
| `S1 CAL 32 18` | Kalibrasyon (şınav/squat: üst alt; plank/hang: min max) |
| `S1 START` / `S1 STOP` | Set başlat / bitir |
| `S1 SESSION NEW` veya `S1 SESSION kod` | Yeni seans |
| `SEL 2` | OLED'de İstasyon 2'yi seç (RFID hedefi) |
| `STATUS`, `HELP` | |
| `CARD 2 E0544558 U02 Ayse` | (PC otomatik) kart SQLite'ta kayıtlı: kullanıcıyı ata |
| `CARDUNKNOWN 2 A1B2C3D4` | (PC otomatik) kart kayıtlı değil |
| `OFFER`, `APPLY`, `OFFERCANCEL` | (PC otomatik) hedef önerisi ve aktarımı: [KOMUT_PROTOKOLU.md](KOMUT_PROTOKOLU.md) |
| `PLANYES 1`, `PLANNO 1` | Öneriyi arayüz olmadan kabul / red (deneme) |
Önek yoksa komut OLED'de seçili istasyona gider (eski tek istasyon komutlarıyla uyum).

## Eski (v1) firmware uyumu
`station_id` olmayan mesajlar İstasyon 1 sayılır. Eski RFID cevabı (`CARDUSER`, `NAME`, `CARD UNKNOWN`) ve eski durum satırı (`distance=... cm reps=...`) desteklenir.
