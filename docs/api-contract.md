# Kontrak REST API (backend ⇄ dashboard dan bot Telegram)

Dashboard (`dashboard/`) dan bot (`backend/app/bot.py`) hanya bicara lewat API ini. Backend asli
harus meniru bentuk respons yang sama. `scripts/mock_api.py` adalah contoh implementasi yang bisa dijalankan.

**Autentikasi:** semua endpoint `/api/*` wajib header `X-API-Key: <API_KEY>`; tanpa atau salah → `401`.
Perintah ke pompa (`POST .../cmd`) hanya boleh diteruskan ke MQTT setelah lolos pemeriksaan ini.

`{id}` = ID perangkat, default `plant01`. Waktu `ts` = detik Unix (UTC).

| Endpoint | Isi respons |
|---|---|
| `GET /api/devices/{id}/latest` | Pembacaan terbaru, lihat di bawah |
| `GET /api/devices/{id}/readings?minutes=60` | Daftar pembacaan valid, urut waktu naik, maks ±300 titik (downsample di server) |
| `GET /api/devices/{id}/watering?limit=10` | `[{ts, trigger, duration, soil_before, soil_after}]`, terbaru dulu. `trigger`: `auto`, `manual`, `emergency`, `telegram`, `dashboard` |
| `GET /api/devices/{id}/alerts?limit=10` | `[{ts, type, message}]`, terbaru dulu. `type`: `tank_empty`, `sensor_error`, `offline`, `deferred_heat` |
| `GET /api/devices/{id}/settings` | `{soil_low, soil_critical, soil_target, tank_min, profile}` |
| `GET /api/profiles` | `[{name, soil_low, soil_critical, soil_target}]` |
| `POST /api/devices/{id}/profile` | Body `{name}`. Mengganti profil dan ambang mengikuti profil. `404` bila tidak ada |
| `POST /api/devices/{id}/cmd` | Body di bawah. Diteruskan ke topik MQTT `plant/{id}/cmd` |

## `latest`
```json
{"id":"plant01","ts":1770000000,"soil":42.5,"temp":31.2,"hum":68,"light":15400,
 "tank":78,"pump":false,"mode":"auto","online":true,"status":"ok","valid":true}
```
- `tank` = **persen** (0–100). Dashboard dan bot juga menerima `true/false`, tapi firmware sebaiknya kirim persen.
- `online` dari topik status/LWT. `false` → dashboard menampilkan alat offline dan menonaktifkan tombol siram.
- `status` (opsional, hasil aturan konteks): `ok`, `watering`, `deferred_heat`, `tank_empty`, `sensor_error`.
- `soil` boleh `null` bila pembacaan terakhir tidak valid.

## `cmd` (body, sama dengan payload MQTT di proposal + `source`)
```json
{"cmd":"water","duration":5,"source":"dashboard"}
{"cmd":"mode","value":"manual","source":"telegram"}
{"cmd":"set","soil_low":30,"soil_critical":15,"soil_target":60,"source":"dashboard"}
```
Validasi di backend: `duration` 1–30 (`422`), `value` ∈ {auto, manual}, urutan `0 < soil_critical < soil_low < soil_target ≤ 100`.
`409` bila tandon kosong (pompa terkunci). Pesan error ada di field `detail` (string, bahasa Indonesia).

## Pasang dashboard di FastAPI (`backend/app/main.py`)
Daftarkan semua route `/api` lebih dulu, baru mount dashboard paling akhir:
```python
from fastapi.staticfiles import StaticFiles
app.mount("/", StaticFiles(directory="../dashboard", html=True), name="dashboard")
```

## Notifikasi Telegram dari backend
```python
from app import notifier
notifier.notify_watered(trigger="auto", duration=6, soil_before=31.2, soil_after=48.0)
notifier.notify_deferred(soil=34.5, temp=33.1, light=31000)
notifier.notify_tank_empty(tank=8)
notifier.notify_sensor_error("nilai tanah macet")
notifier.notify_offline(); notifier.notify_online()
```
Tidak pernah melempar error. Notifikasi sejenis dibatasi satu per beberapa menit (cooldown) agar chat tidak spam.
