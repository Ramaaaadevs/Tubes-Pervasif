# Hasil Uji Sistem SmartPlantCare (19 Desember 2026)

Catatan hasil pengecekan alat, koneksi MQTT, backend, dashboard web, dan bot Telegram.

## 1. Uji Perangkat Keras
- **ESP32 DevKit (`115200` baud):** Menyala normal, tersambung ke WiFi hotspot 2.4 GHz (`Siapa cepat dia dapat`), dan jam NTP sinkron.
- **Sensor LDR (`GPIO35`):** Angka berubah sesuai cahaya ruangan (`~19.400–20.047 lux` saat terang dan turun ke `0 lux` saat ditutup tangan).
- **Sensor HC-SR04 (`TRIG D5 / ECHO D18`, suplai `3,3V` langsung):** Membaca jarak permukaan air tandon `4,1–5,6 cm` (`95–100%`).
- **Relay 5V (`GPIO26`) + Pompa:** Dipasang resistor *pull-up* `1 kΩ` ke `5V` dan LED kuning seri agar bisa mati sempurna saat standby. Perintah `low` dan `water` berhasil menyalakan relay dan memutar pompa.
  - *Catatan:* Saat menyalakan pompa sambil ESP32 dicolok ke USB laptop, percikan motor pompa bisa bikin port USB laptop putus sesaat. Solusinya, saat demo lewat MQTT, ESP32 dipindah ke casan/powerbank terpisah.
- **Soil Moisture v2.0 (`D34`) & DHT22 (`D4`):** Sensor fisik rusak (`Soil_ADC = 0` dan `DHT22 GAGAL BACA`), sehingga dilepas dan diganti simulasi di firmware (`SIMULATE_SOIL_DHT = true`).

## 2. Uji Keseluruhan (MQTT, Backend, Web, Telegram)
- **Broker Mosquitto lokal (`:1883`):** Status `online` muncul dan data JSON `plant/plant01/telemetry` masuk tiap 3 detik.
- **Uji siram 5 detik via MQTT:** Pompa nyala penuh 5 detik, angka simulasi `soil` naik bertahap (`42,0% → 45,0% → 48,0%`), lalu pompa mati lagi otomatis.
- **Backend & Web (`http://127.0.0.1:8000/`):** `/health` menjawab `{"ok":true,"mqtt_connected":true,"device":"plant01"}`; grafik sensor, tombol **Siram sekarang**, dan riwayat siram berjalan lancar.
- **Bot Telegram:** Aktif untuk 2 Chat ID (`1909395095` dan `5051048643`), perintah `/status` dan `/siram` jalan serta notifikasi otomatis masuk ke chat.
