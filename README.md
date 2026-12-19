# SmartPlantCare

Sistem monitoring dan penyiraman tanaman otomatis berbasis konteks (ESP32, MQTT, Telegram).

## Struktur

- `firmware/`  kode ESP32 (PlatformIO)
- `backend/`   MQTT subscriber, validasi, aturan, database, bot Telegram
- `dashboard/` tampilan web
- `scripts/`   simulasi data tanpa hardware
- `docs/`      proposal, skema rangkaian, hasil uji, screenshot
- `poster/`    poster A1/A2

## Setup

    cp firmware/include/config.example.h firmware/include/config.h
    cp backend/.env.example backend/.env
    cd backend && python -m venv .venv && source .venv/bin/activate
    pip install -r requirements.txt

## Dashboard, bot Telegram, dan mode simulasi

Isi `backend/.env` (`API_KEY`, `TELEGRAM_TOKEN`, `ALLOWED_CHAT_IDS`). Chat ID didapat dengan mengirim `/id` ke bot.

    cd backend
    python ../scripts/mock_api.py     # API tiruan + dashboard di http://127.0.0.1:8000
    python -m app.bot                 # bot Telegram (terminal lain)

`mock_api.py` dipakai selama backend asli belum selesai. Kontrak endpoint: `docs/api-contract.md`.

## Mode Operasional Saat Ini (Demo & Simulasi)

- **Sensor Fisik Aktif:** `LDR` (`GPIO35`), `HC-SR04` (`D5`/`D18`, suplai `3,3V` langsung), dan `Relay 5V + Pompa` (`GPIO26` dengan pull-up `1 kΩ` + LED kuning seri di `docs/rakit-ulang-cepat-3d.html`).
- **Simulasi Realistis (`SIMULATE_SOIL_DHT = true` di `firmware/include/config.h`):** Nilai `soil`, `temp`, dan `hum` disimulasikan di firmware ESP32 karena modul fisik `Soil v2.0` & `DHT22` dilepas. Untuk simulasi penuh tanpa ESP32, gunakan `scripts/simulate.py`.
- **Menjalankan Backend + Dashboard + Bot (Broker Mosquitto lokal `:1883`):**

      cd backend
      .venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000   # Dashboard di http://127.0.0.1:8000/
      .venv/bin/python -m app.bot                                 # Terminal lain: Bot Telegram

- Panduan lengkap presentasi & hasil uji: lihat `docs/CHEATSHEET_PRESENTASI.md` dan `docs/test-results.md`.
