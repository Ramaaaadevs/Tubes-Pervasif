"""Notifikasi Telegram yang dikirim backend (dipanggil dari mqtt_sub.py / rules.py).

Contoh pemakaian di backend:
    from app import notifier
    notifier.notify_watered(trigger="auto", duration=6, soil_before=31.2, soil_after=48.0)
    notifier.notify_tank_empty(tank=8)

Fungsi bersifat sinkron (aman dipanggil dari thread MQTT) dan tidak pernah melempar error:
kalau Telegram tidak terjangkau, kegagalan hanya dicatat di log agar logika penyiraman tidak terganggu.
Notifikasi sejenis dibatasi satu per COOLDOWN detik agar chat tidak penuh saat kondisi berulang.
"""
import html
import logging
import os
import time

import httpx
from dotenv import load_dotenv

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
log = logging.getLogger("notifier")

TOKEN = os.getenv("TELEGRAM_TOKEN", "")
COOLDOWN = {"tank_empty": 1800, "sensor_error": 900, "offline": 600, "deferred": 1800}
_last = {}


def allowed_chat_ids():
    return [int(x) for x in os.getenv("ALLOWED_CHAT_IDS", "").replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()]


def send(text, kind=None):
    """Kirim teks HTML ke semua chat ID terdaftar. Mengembalikan True bila minimal satu terkirim."""
    if not TOKEN:
        log.warning("TELEGRAM_TOKEN kosong, notifikasi dilewati")
        return False
    if kind and time.time() - _last.get(kind, 0) < COOLDOWN.get(kind, 0):
        return False
    ok = False
    for chat_id in allowed_chat_ids():
        try:
            r = httpx.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage",
                           json={"chat_id": chat_id, "text": text, "parse_mode": "HTML"}, timeout=10)
            r.raise_for_status()
            ok = True
        except Exception as e:  # jaringan putus, token salah, dll
            log.warning("Gagal kirim notifikasi ke %s: %s", chat_id, type(e).__name__)
    if ok and kind:
        _last[kind] = time.time()
    return ok


def _n(v, d=1):
    return "--" if v is None else f"{v:.{d}f}".rstrip("0").rstrip(".") if d else f"{v:.0f}"


# ---- isi pesan (fungsi murni, mudah dites) ----
def msg_watered(trigger, duration, soil_before, soil_after):
    label = {"auto": "otomatis", "manual": "manual", "emergency": "darurat", "telegram": "dari Telegram", "dashboard": "dari dashboard"}.get(trigger, str(trigger))
    return (f"💧 <b>Penyiraman selesai</b> ({html.escape(label)})\n"
            f"Durasi pompa: {_n(duration, 0)} detik\n"
            f"Kelembapan tanah: {_n(soil_before)}% → {_n(soil_after)}%")


def msg_deferred(soil, temp, light):
    return (f"⏳ <b>Siram ditunda</b>\nTanah {_n(soil)}% mulai kering, tapi siang sedang terik "
            f"({_n(temp)} °C, {_n(light, 0)} lux). Akan disiram saat lebih sejuk.")


def msg_tank_empty(tank=None):
    extra = "" if tank is None else f" (sisa {_n(tank, 0)}%)"
    return f"🚫 <b>Tandon hampir kosong</b>{extra}\nPompa dikunci agar tidak berjalan tanpa air. Isi ulang tandon."


def msg_sensor_error(detail="data tidak valid"):
    return f"⚠️ <b>Sensor bermasalah</b>\n{html.escape(detail)}. Pompa dikunci sampai pembacaan normal."


def msg_offline():
    return "🔌 <b>Perangkat offline</b>\nAlat terputus dari broker. Penyiraman otomatis tetap jalan dengan aturan tersimpan."


def msg_online():
    return "✅ <b>Perangkat online kembali</b>\nData yang tertahan sedang disinkronkan."


# ---- fungsi yang dipanggil backend ----
def notify_watered(trigger, duration, soil_before, soil_after):
    return send(msg_watered(trigger, duration, soil_before, soil_after))


def notify_deferred(soil, temp, light):
    return send(msg_deferred(soil, temp, light), kind="deferred")


def notify_tank_empty(tank=None):
    return send(msg_tank_empty(tank), kind="tank_empty")


def notify_sensor_error(detail="data tidak valid"):
    return send(msg_sensor_error(detail), kind="sensor_error")


def notify_offline():
    return send(msg_offline(), kind="offline")


def notify_online():
    return send(msg_online())
