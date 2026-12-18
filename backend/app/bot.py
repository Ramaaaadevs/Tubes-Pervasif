"""Bot Telegram SmartPlant Care (mode polling, tanpa IP publik).

Jalankan dari folder backend:   python -m app.bot
Bot tidak menyentuh database atau MQTT langsung; semua lewat REST API backend
(lihat docs/api-contract.md), sehingga aturan dan validasi tetap satu pintu di backend.
Hanya chat ID di ALLOWED_CHAT_IDS yang boleh memakai perintah.
"""
import html
import logging
import os
import time

import httpx
from dotenv import load_dotenv
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import Application, CallbackQueryHandler, CommandHandler, ContextTypes

load_dotenv(os.path.join(os.path.dirname(__file__), "..", ".env"))
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
logging.getLogger("httpx").setLevel(logging.WARNING)  # URL request memuat token, jangan dicatat
log = logging.getLogger("bot")

TOKEN = os.getenv("TELEGRAM_TOKEN", "")
API_BASE = os.getenv("API_BASE", "http://127.0.0.1:8000").rstrip("/")
API_KEY = os.getenv("API_KEY", "")
DEVICE = os.getenv("DEVICE_ID", "plant01")
ALLOWED = {int(x) for x in os.getenv("ALLOWED_CHAT_IDS", "").replace(" ", "").split(",") if x.strip().lstrip("-").isdigit()}
MAX_WATER_S = 30
DEFAULT_WATER_S = 5
STALE_S = 60
SETTING_NAMES = {"soil_low": "mulai siram", "soil_critical": "batas kritis", "soil_target": "target berhenti"}

HELP = (
    "<b>Perintah SmartPlant Care</b>\n"
    "/status  kondisi tanaman sekarang\n"
    "/siram [detik]  siram manual (default 5, maks 30)\n"
    "/mode [auto|manual]  lihat atau ganti mode\n"
    "/ambang  lihat ambang, ubah: /ambang soil_low 35\n"
    "/riwayat [jumlah]  riwayat siram terakhir\n"
    "/profil [nama]  lihat atau ganti profil tanaman\n"
    "/id  tampilkan chat ID kamu"
)


class ApiError(Exception):
    pass


async def call(method, path, **kw):
    try:
        async with httpx.AsyncClient(base_url=API_BASE, headers={"X-API-Key": API_KEY}, timeout=10) as c:
            r = await c.request(method, path, **kw)
    except httpx.HTTPError:
        raise ApiError("Backend tidak merespons. Coba lagi sebentar.")
    if r.status_code >= 400:
        try:
            detail = r.json().get("detail")
        except Exception:
            detail = None
        raise ApiError(detail if isinstance(detail, str) else f"Backend membalas {r.status_code}.")
    return r.json()


dev = lambda p: f"/api/devices/{DEVICE}/{p}"
e = html.escape


def _n(v, d=1):
    return "--" if v is None else f"{v:.{d}f}".rstrip("0").rstrip(".") if d else f"{v:.0f}"


def clock(ts):
    return time.strftime("%d/%m %H:%M", time.localtime(ts))


def tank_text(tank):
    if isinstance(tank, bool):
        return "ada air" if tank else "kosong"
    return "--" if tank is None else f"{tank:.0f}%"


def format_status(l, s):
    """Susun teks /status dari respons latest dan settings."""
    age = time.time() - l["ts"]
    if l.get("online") is False:
        conn = f"🔴 Offline (data terakhir {clock(l['ts'])})"
    elif age > STALE_S:
        conn = f"🟠 Data lama ({clock(l['ts'])})"
    else:
        conn = "🟢 Online"
    soil = l.get("soil")
    if soil is None:
        verdict = "Data tanah belum valid"
    elif soil < s["soil_critical"]:
        verdict = "Sangat kering, perlu air segera"
    elif soil < s["soil_low"]:
        verdict = "Mulai kering"
    else:
        verdict = "Lembap, aman"
    notes = {"deferred_heat": "⏳ Siram ditunda karena siang terik", "tank_empty": "🚫 Tandon kosong, pompa terkunci",
             "sensor_error": "⚠️ Sensor bermasalah, pompa terkunci", "watering": "💧 Sedang menyiram"}
    note = notes.get(l.get("status"))
    lines = [f"<b>{e(str(l.get('id', DEVICE)))}</b>  {conn}", "",
             f"Tanah: <b>{_n(soil)}%</b> ({verdict})",
             f"Suhu: {_n(l.get('temp'))} °C   Udara: {_n(l.get('hum'), 0)}%",
             f"Cahaya: {_n(l.get('light'), 0)} lux",
             f"Tandon: {tank_text(l.get('tank'))}",
             f"Pompa: {'menyala' if l.get('pump') else 'mati'}   Mode: {l.get('mode', '--')}"]
    if note:
        lines += ["", note]
    return "\n".join(lines)


def format_history(items):
    if not items:
        return "Belum ada riwayat penyiraman."
    out = ["<b>Riwayat siram</b>"]
    for x in items:
        out.append(f"{clock(x['ts'])}  {e(str(x.get('trigger', '')))}  {_n(x.get('duration'), 0)} dtk  "
                   f"{_n(x.get('soil_before'))}→{_n(x.get('soil_after'))}%")
    return "\n".join(out)


def status_keyboard(mode):
    other = "manual" if mode == "auto" else "auto"
    return InlineKeyboardMarkup([[
        InlineKeyboardButton(f"Siram {DEFAULT_WATER_S} dtk", callback_data=f"water:{DEFAULT_WATER_S}"),
        InlineKeyboardButton(f"Ganti ke {other}", callback_data=f"mode:{other}"),
        InlineKeyboardButton("Segarkan", callback_data="refresh"),
    ]])


# ---------- pengaman akses ----------
def authorized(fn):
    async def wrapper(update: Update, ctx: ContextTypes.DEFAULT_TYPE):
        chat = update.effective_chat
        if chat is None or chat.id not in ALLOWED:
            log.warning("Akses ditolak dari chat %s", getattr(chat, "id", None))
            if update.callback_query:
                await update.callback_query.answer("Akses ditolak.", show_alert=True)
            elif update.message:
                await update.message.reply_text("Akses ditolak. Pakai /id lalu minta admin mendaftarkan chat ID kamu.")
            return
        try:
            await fn(update, ctx)
        except ApiError as err:
            await _reply(update, f"⚠️ {e(str(err))}")
        except Exception:
            log.exception("Error di handler %s", fn.__name__)
            await _reply(update, "⚠️ Terjadi kesalahan. Coba lagi.")
    wrapper.__name__ = fn.__name__
    return wrapper


async def _reply(update, text, **kw):
    kw.setdefault("parse_mode", "HTML")
    if update.callback_query:
        await update.callback_query.message.reply_text(text, **kw)
    else:
        await update.message.reply_text(text, **kw)


# ---------- aksi bersama (dipakai perintah dan tombol) ----------
async def do_water(duration):
    latest = await call("GET", dev("latest"))
    if latest.get("online") is False:
        raise ApiError("Alat offline, perintah siram tidak bisa dikirim.")
    if latest.get("status") == "tank_empty":
        raise ApiError("Tandon kosong, pompa terkunci. Isi air dulu.")
    await call("POST", dev("cmd"), json={"cmd": "water", "duration": duration, "source": "telegram"})
    return f"💧 Perintah siram {duration} detik dikirim. Hasilnya akan diberitahukan setelah selesai."


async def do_mode(value):
    await call("POST", dev("cmd"), json={"cmd": "mode", "value": value, "source": "telegram"})
    return f"Mode diubah ke <b>{value}</b>."


async def send_status(update):
    latest, settings = await call("GET", dev("latest")), await call("GET", dev("settings"))
    await _reply(update, format_status(latest, settings), reply_markup=status_keyboard(latest.get("mode", "auto")))


# ---------- perintah ----------
async def cmd_id(update, ctx):
    await update.message.reply_text(f"Chat ID kamu: {update.effective_chat.id}")


@authorized
async def cmd_start(update, ctx):
    await _reply(update, "Halo! Bot SmartPlant Care siap.\n\n" + HELP)


@authorized
async def cmd_status(update, ctx):
    await send_status(update)


@authorized
async def cmd_siram(update, ctx):
    d = DEFAULT_WATER_S
    if ctx.args:
        try:
            d = int(ctx.args[0])
        except ValueError:
            return await _reply(update, "Format: /siram [detik], contoh /siram 5")
    if not 1 <= d <= MAX_WATER_S:
        return await _reply(update, f"Durasi harus 1 sampai {MAX_WATER_S} detik.")
    await _reply(update, await do_water(d))


@authorized
async def cmd_mode(update, ctx):
    if not ctx.args:
        latest = await call("GET", dev("latest"))
        m = latest.get("mode", "--")
        return await _reply(update, f"Mode sekarang: <b>{m}</b>\nGanti dengan /mode auto atau /mode manual.",
                            reply_markup=status_keyboard(m))
    v = ctx.args[0].lower()
    if v not in ("auto", "manual"):
        return await _reply(update, "Pilihan mode: auto atau manual.")
    await _reply(update, await do_mode(v))


@authorized
async def cmd_ambang(update, ctx):
    s = await call("GET", dev("settings"))
    if not ctx.args:
        rows = "\n".join(f"{k}: <b>{s[k]}%</b>  ({v})" for k, v in SETTING_NAMES.items())
        return await _reply(update, f"<b>Ambang sekarang</b>\n{rows}\n\nUbah: /ambang soil_low 35")
    if len(ctx.args) != 2 or ctx.args[0] not in SETTING_NAMES:
        return await _reply(update, "Format: /ambang soil_low|soil_critical|soil_target nilai")
    try:
        val = float(ctx.args[1].replace(",", "."))
    except ValueError:
        return await _reply(update, "Nilai harus angka, contoh: /ambang soil_low 35")
    new = {**s, ctx.args[0]: val}
    if not 0 < new["soil_critical"] < new["soil_low"] < new["soil_target"] <= 100:
        return await _reply(update, "Urutan harus: soil_critical &lt; soil_low &lt; soil_target (maks 100).")
    await call("POST", dev("cmd"), json={"cmd": "set", ctx.args[0]: val, "source": "telegram"})
    await _reply(update, f"Ambang <b>{ctx.args[0]}</b> diubah ke {_n(val)}%.")


@authorized
async def cmd_riwayat(update, ctx):
    n = 5
    if ctx.args and ctx.args[0].isdigit():
        n = max(1, min(10, int(ctx.args[0])))
    await _reply(update, format_history(await call("GET", dev("watering"), params={"limit": n})))


@authorized
async def cmd_profil(update, ctx):
    profiles, s = await call("GET", "/api/profiles"), await call("GET", dev("settings"))
    if not ctx.args:
        names = "\n".join(f"{'▶ ' if p['name'] == s.get('profile') else '   '}{e(p['name'])}" for p in profiles)
        return await _reply(update, f"<b>Profil tanaman</b>\n{names}\n\nGanti: /profil nama profil")
    name = " ".join(ctx.args)
    match = next((p for p in profiles if p["name"].lower() == name.lower()), None) or \
            next((p for p in profiles if name.lower() in p["name"].lower()), None)
    if not match:
        return await _reply(update, "Profil tidak ditemukan. Lihat daftar dengan /profil.")
    await call("POST", dev("profile"), json={"name": match["name"]})
    await _reply(update, f"Profil diganti ke <b>{e(match['name'])}</b>. Ambang ikut menyesuaikan.")


@authorized
async def on_button(update, ctx):
    q = update.callback_query
    await q.answer()
    kind, _, val = (q.data or "").partition(":")
    if kind == "water" and val.isdigit() and 1 <= int(val) <= MAX_WATER_S:
        await _reply(update, await do_water(int(val)))
    elif kind == "mode" and val in ("auto", "manual"):
        await _reply(update, await do_mode(val))
    elif kind == "refresh":
        await send_status(update)


def build_app():
    if not TOKEN:
        raise SystemExit("TELEGRAM_TOKEN belum diisi di backend/.env")
    if not ALLOWED:
        log.warning("ALLOWED_CHAT_IDS kosong: semua perintah akan ditolak")
    app = Application.builder().token(TOKEN).build()
    for name, fn in [("start", cmd_start), ("help", cmd_start), ("id", cmd_id), ("status", cmd_status), ("siram", cmd_siram),
                     ("mode", cmd_mode), ("ambang", cmd_ambang), ("riwayat", cmd_riwayat), ("profil", cmd_profil)]:
        app.add_handler(CommandHandler(name, fn))
    app.add_handler(CallbackQueryHandler(on_button))
    return app


if __name__ == "__main__":
    log.info("Bot jalan (polling), %d chat terdaftar", len(ALLOWED))
    build_app().run_polling(drop_pending_updates=True)
