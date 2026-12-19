# Cheatsheet Presentasi SmartPlantCare (Versi Hardware, Kabel & Tanya Jawab)

Pegangan cepat kalau dosen menunjuk komponen, kabel, atau menanyakan cara kerja & kalibrasi tanpa harus menghafal istilah coding.

---

## 1. Fungsi Alat-Alat yang Ada di Meja

- **ESP32 + Papan Hitam (Expansion Board):** Otak alatnya. Membaca sensor, memutuskan kapan pompa menyala, lalu mengirim data lewat WiFi ke laptop. Papan hitam bawahnya cuma pemecah pin supaya kabel gampang dicolok dan ada label `D35`, `D26`, `D5`, `D18`, `GND`, `5V`, `3.3V`.
- **Breadboard Putih:** Papan penghubung kabel tanpa solder.
  - **Baris paling atas (garis merah `+` & biru `-`):** Jalur listrik **`3,3V`** dan **`GND`** untuk sensor-sensor kecil (`LDR` dan `HC-SR04`).
  - **Baris paling bawah (garis merah `+` & biru `-`):** Jalur listrik **`5V`** dan **`GND`** khusus untuk **`Relay 5V`** + **`LED Kuning`** + **`Resistor`**.
  - **Area tengah (`F–J`, lubang bernomor 5 lubang vertikal):** Tiap 1 angka kolom (misal kolom `40`), lubang `f-g-h-i-j` nyambung satu sama lain ke bawah.
- **Sensor LDR (papan biru kecil dengan sensor kaca bergelombang):** Mengukur **terang/gelap cahaya sekitar** (satuan `lux`). Dipakai sistem supaya kalau siang terlalu terik, penyiraman ditunda dulu biar air tidak cepat menguap.
- **Sensor HC-SR04 (bentuk 2 tabung mata silver):** Mengukur **tinggi air di tandon** pakai pantulan suara ultrasonik tanpa menyentuh air (biar tidak berkarat).
- **Modul Relay 5V (kotak biru Songle) + Pompa Celup + Adaptor:** Saklar otomatis untuk pompa air. ESP32 tenaganya terlalu kecil untuk memutar pompa langsung, jadi ESP32 cukup memerintah Relay agar menyambung/memutus listrik dari adaptor ke pompa.
- **Resistor `1 kΩ` (cokelat-hitam-merah) + LED Kuning:** Pasangan penahan & penanda sinyal di jalur `D26 → Relay`.
- **Unit Soil & DHT22 (tidak dipasang di alat):** Sensor fisik bawaannya rusak saat diuji (`Soil` selalu terbaca `0`, `DHT22` gagal baca), jadi dilepas dan nilainya disimulasikan secara realistis di dalam ESP32 sesuai aturan tugas besar (Bab 4 Poin 3).

---

## 2. Peta Kabel: Kalau Dosen Nunjuk "Kabel Ini Buat Apa?"

### A. Kabel Daya Utama (dari ESP32 ke Breadboard)
- **Pin `3.3V` (area JUMP) → Garis Merah `+` Atas Breadboard:** Membagi listrik `3,3V` ke sensor `LDR` dan `HC-SR04`.
- **Pin `5V` (area JUMP) → Garis Merah `+` Bawah Breadboard:** Membagi listrik `5V` untuk menggerakkan kumparan Relay.
- **Pin `GND` ESP32 → Garis Biru `-` Atas Breadboard:** Jalur negatif/ground utama.
- **Jumper Penghubung Garis Biru `-` Atas → Garis Biru `-` Bawah:** Menyamakan jalur negatif atas dan bawah biar semua komponen satu ground.

### B. Kabel Sensor Cahaya (`LDR` — 3 kabel)
- **`VCC` LDR → Garis Merah `+` Atas (`3,3V`):** Sumber daya LDR.
- **`GND` LDR → Garis Biru `-` Atas:** Ground LDR.
- **`AO` LDR → Pin `D35` (sisi kiri ESP32, baris paling luar):** Mengirim nilai cahaya analog ke ESP32. *(Pin `DO` di LDR memang sengaja dikosongkan karena kita butuh angka lux-nya, bukan cuma nyala/mati).*

### C. Kabel Sensor Tandon (`HC-SR04` — 4 kabel)
- **`VCC` HC-SR04 → Garis Merah `+` Atas (`3,3V`):** Sumber daya HC-SR04 *(modul kita versi `3,3V–5V`, jadi langsung aman di `3,3V`)*.
- **`GND` HC-SR04 → Garis Biru `-` Atas:** Ground HC-SR04.
- **`TRIG` → Pin `D5` (sisi kanan ESP32, baris paling luar):** ESP32 mengirim tembakan gelombang suara lewat kabel ini.
- **`ECHO` → Pin `D18` (sisi kanan ESP32, baris paling luar):** Pantulan suara dari permukaan air kembali ke ESP32 lewat kabel ini. *(Tidak pakai resistor pembagi karena sudah disuplai `3,3V`)*.

### D. Kabel Relay, Resistor, LED Kuning & Pompa
- **`VCC` Relay (kanan, dekat lampu hijau) → Garis Merah `+` Bawah (`5V`):** Daya penggerak saklar relay.
- **`GND` Relay (tengah) → Garis Biru `-` Bawah:** Ground relay.
- **`IN` Relay (kiri, dekat lampu merah) → Lubang `40f` (breadboard bawah):** Jalur perintah nyala/mati relay.
- **Resistor `1 kΩ` (`40g` → Garis Merah `+` Bawah `5V`):** Menahan sinyal `IN` di `5V` saat standby supaya relay mati bersih dan tidak bocor nyala terus.
- **LED Kuning (`40h` kaki panjang `+` → `43h` kaki pendek `-`):** Penahan selisih tegangan dari pin `3,3V` ESP32 sekaligus lampu indikator saat pompa aktif.
- **Lubang `43j` → Pin `D26` (sisi kiri ESP32, baris paling luar):** Jalur sinyal kontrol dari ESP32 untuk menyalakan/mematikan relay.
- **Baut Biru Relay (`NO` & `COM`) ↔ Kabel Pompa ↔ Jack Adaptor:** Saklar pemutus jalur positif `+` dari adaptor ke pompa (jalur `-` adaptor langsung nyambung ke `-` pompa).

---

## 3. "Apa Jadinya Kalau Salah Satu Komponen/Kabel Dilepas?"

- **Kalau `LDR` (`D35`) dilepas:** Angka cahaya di web jadi acak/tidak akurat. Sistem tidak bisa mendeteksi kondisi siang terik (`> 30.000 lux`), jadi fitur *tunda siram saat terik* tidak akurat lagi.
- **Kalau `HC-SR04` (`D5`/`D18`) dilepas:** Jarak air tidak terbaca (`timeout`), persentase tandon turun jadi `0%`, tapi sensor dianggap tidak valid sehingga fitur pengaman *tandon kosong* tidak bisa mengecek air asli.
- **Kalau `LED Kuning` atau `Resistor 1 kΩ` di breadboard dilepas (dan `IN` dicolok langsung ke `D26`):** Relay 5V jadi **nyala terus tidak mau mati**, karena pin ESP32 maksimal cuma `3,3V` sedangkan relay `5V` butuh mendekati `5V` di pin `IN` untuk berhenti menarik saklarnya.
- **Kalau `Pompa` atau `Adaptor Pompa` dicabut:** ESP32, Dashboard, Bot Telegram, lampu hijau relay, dan LED kuning tetap menyala normal saat disiram — cuma airnya saja tidak keluar.
- **Kalau `WiFi / Laptop` dimatikan:** ESP32 tetap bisa menyiram otomatis sendiri berdasarkan aturan terakhir yang tersimpan di memorinya, lalu data sensor disimpan dulu di memori internal ESP32 sampai WiFi nyala lagi.

---

## 4. Ada Kalibrasinya Nggak? Bagaimana Caranya?

**Ada!** Semua sensor punya angka patokan kalibrasi di [`firmware/src/sensors.h`](../firmware/src/sensors.h):

1. **Kalibrasi Sensor Tandon (`HC-SR04`):**
   - **Cara kerjanya:** Sistem membandingkan jarak pantulan air (`cm`) terhadap dua batas:
     - `tankEmptyCm = 20.0 cm` (jarak sensor ke dasar tandon saat air kosong → dihitung **`0%`**).
     - `tankFullCm = 4.0 cm` (jarak sensor ke permukaan air saat tandon penuh → dihitung **`100%`**).
   - **Kalau wadah air diganti lebih tinggi/pendek:** Tinggal ukur pakai penggaris jarak sensor ke dasar wadah (jadi `tankEmptyCm`) dan jarak saat air penuh (jadi `tankFullCm`), lalu masukkan angkanya ke `sensors.h`.
   - **Pengaman tandon:** Jika isi tandon di bawah **`15%`**, pompa otomatis dikunci (`tank_empty`) agar pompa celup tidak terbakar.

2. **Kalibrasi Sensor Cahaya (`LDR`):**
   - **Patokan di ESP32:** Nilai ADC mentah `0–4095` dipetakan terbalik karena modul LDR kita makin terang nilai ADC-nya makin kecil:
     - `ldrDarkRaw = 3800` (gelap total/ditutup → **`0 lux`**)
     - `ldrBrightRaw = 400` (cahaya sangat terang → **`40.000 lux`**)
   - Di ruangan normal sekarang terbaca sekitar **`18.000–20.000 lux`**; kalau ditutup tangan turun langsung ke **`0 lux`**.
   - **Batas kerja di sistem:** Kalau cahaya di atas **`30.000 lux`** (terik) dan suhu di atas **`32°C`**, siram otomatis ditunda.

3. **Kalibrasi Sensor Tanah (`Soil`) & Cara Cek di Serial (`c`):**
   - Jika pakai sensor tanah fisik yang sehat, patokannya: udara kering = `3200` (`0%`), dicelup air = `1300` (`100%`). Untuk cek angka mentahnya, di firmware ada perintah serial **`c`** (ketik `c` di Serial Monitor `115200` baud selama 10 detik untuk melihat angka mentah `Soil_ADC`, `LDR_ADC`, dan `HC-SR04 cm` secara langsung).
   - Karena sekarang pakai simulasi (`SIMULATE_SOIL_DHT = true`), angka tanah mulai dari **`42%`**, naik **`+3%`** tiap 3 detik saat pompa menyala (maks `75%`), dan turun pelan **`-0,5%`** setelah pompa mati.

---

## 5. Urutan Menyalakan Alat Saat Tiba di Prodi

1. Nyalakan hotspot **`Siapa cepat dia dapat`** (2.4 GHz), konekkan laptop, pastikan Mosquitto hidup:
   ```bash
   sudo systemctl restart mosquitto
   ```
2. **Update IP laptop baru ke ESP32** *(kalau IP berubah)* — colok USB ESP32 sebentar ke laptop:
   ```bash
   cd /mnt/884843CF4843BAA8/PERVASIF/smartplantcare/firmware && IP=$(ip -4 -o addr show wlp2s0 | awk '{print $4}' | cut -d/ -f1) && sed -i "s/#define MQTT_HOST.*/#define MQTT_HOST  \"$IP\"/" include/config.h && echo "IP baru: $IP" && pio run -t upload
   ```
   Setelah `SUCCESS`, cabut dari laptop lalu **colok ESP32 ke casan / powerbank**.
3. **Terminal 1 (Backend + Dashboard):** *(ganti `<TOKEN_BOT>` dengan token BotFather-mu)*
   ```bash
   cd /mnt/884843CF4843BAA8/PERVASIF/smartplantcare/backend && MQTT_HOST=127.0.0.1 MQTT_PORT=1883 MQTT_USER="" MQTT_PASS="" DEVICE_ID=plant01 API_KEY=smartplant123 TELEGRAM_TOKEN="<TOKEN_BOT>" ALLOWED_CHAT_IDS="1909395095,5051048643" .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
   ```
4. **Terminal 2 (Bot Telegram):**
   ```bash
   cd /mnt/884843CF4843BAA8/PERVASIF/smartplantcare/backend && TELEGRAM_TOKEN="<TOKEN_BOT>" API_BASE="http://127.0.0.1:8000" API_KEY="smartplant123" DEVICE_ID="plant01" ALLOWED_CHAT_IDS="1909395095,5051048643" .venv/bin/python -m app.bot
   ```
5. Buka **`http://127.0.0.1:8000/`** (API Key: **`smartplant123`**), celupkan pompa ke air, dan colok adaptor pompa ke stopkontak.
