"""API tiruan untuk mengembangkan dashboard dan bot tanpa hardware dan tanpa backend asli.

Jalankan dari folder backend (agar paket FastAPI/uvicorn dari venv terpakai):
    python ../scripts/mock_api.py
Dashboard: http://127.0.0.1:8000/   (kunci akses: API_KEY di backend/.env, default "dev-key")

Kontrak endpoint ada di docs/api-contract.md. Backend asli harus meniru bentuk respons yang sama.
"""
import math
import os
import random
import threading
import time
from pathlib import Path

import uvicorn
from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

ROOT = Path(__file__).resolve().parent.parent
load_dotenv(ROOT / "backend" / ".env")
API_KEY = os.getenv("API_KEY") or "dev-key"
DEVICE = os.getenv("DEVICE_ID", "plant01")

PROFILES = [
    {"name": "Tanaman hias umum", "soil_low": 35, "soil_critical": 20, "soil_target": 60},
    {"name": "Sukulen (tahan kering)", "soil_low": 20, "soil_critical": 10, "soil_target": 40},
    {"name": "Sayuran (butuh lembap)", "soil_low": 45, "soil_critical": 30, "soil_target": 70},
]
lock = threading.Lock()
now = lambda: int(time.time())

state = {
    "soil": 58.0, "tank": 80.0, "pump": False, "mode": "auto", "online": True, "status": "ok",
    "pump_until": 0, "last_water": 0, "pulses": 0,
}
settings = {"soil_low": 35, "soil_critical": 20, "soil_target": 60, "tank_min": 15, "profile": PROFILES[0]["name"]}
readings, watering, alerts = [], [], []


def env(ts):
    hour = (ts % 86400) / 3600 + 7  # kira-kira WIB
    sun = max(0.0, math.sin((hour - 6) / 12 * math.pi))
    return 25 + 8 * sun + random.uniform(-0.4, 0.4), 55 - 15 * sun + random.uniform(-2, 2), 200 + 36000 * sun * random.uniform(0.85, 1)


def add_alert(kind, msg):
    alerts.insert(0, {"ts": now(), "type": kind, "message": msg})
    del alerts[50:]


def start_water(duration, trigger):
    soil_before = state["soil"]
    state.update(pump=True, pump_until=now() + duration, status="watering", last_water=now())
    watering.insert(0, {"ts": now(), "trigger": trigger, "duration": duration,
                        "soil_before": round(soil_before, 1), "soil_after": round(min(100, soil_before + duration * 1.4), 1)})
    del watering[100:]
    state["_gain"] = duration * 1.4


def tick(dt=3):
    t = now()
    temp, hum, light = env(t)
    if state["pump"]:
        state["soil"] = min(100, state["soil"] + state.get("_gain", 5) / max(1, (state["pump_until"] - state["last_water"])) * dt)
        state["tank"] = max(0, state["tank"] - 0.6 * dt)
        if t >= state["pump_until"]:
            state.update(pump=False, status="ok")
    else:
        state["soil"] = max(0, state["soil"] - random.uniform(0.02, 0.09) * dt / 3 * (1 + light / 40000))
    if state["tank"] < settings["tank_min"]:
        if state["status"] != "tank_empty":
            add_alert("tank_empty", "Tandon hampir kosong, pompa dikunci.")
        state["status"] = "tank_empty"
        state["pump"] = False
    elif state["status"] == "tank_empty":
        state["status"] = "ok"
    if state["mode"] == "auto" and not state["pump"] and state["status"] != "tank_empty" and t - state["last_water"] > 90:
        if state["soil"] < settings["soil_critical"]:
            start_water(8, "emergency")
        elif state["soil"] < settings["soil_low"]:
            if light > 30000 and temp > 32:
                if state["status"] != "deferred_heat":
                    add_alert("deferred_heat", "Tanah mulai kering tapi siang terik, siram ditunda.")
                state["status"] = "deferred_heat"
            else:
                start_water(6, "auto")
    return {"id": DEVICE, "ts": t, "soil": round(state["soil"], 1), "temp": round(temp, 1), "hum": round(hum),
            "light": round(light), "tank": round(state["tank"]), "pump": state["pump"], "mode": state["mode"]}


def loop():
    while True:
        time.sleep(3)
        with lock:
            r = tick()
            readings.append(r)
            del readings[: max(0, len(readings) - 3000)]


def seed():
    """Isi riwayat 24 jam ke belakang supaya grafik langsung terisi."""
    t0 = now() - 86400
    state["soil"] = 62.0
    for i in range(720):
        ts = t0 + i * 120
        temp, hum, light = env(ts)
        state["soil"] -= random.uniform(0.04, 0.12) * (1 + light / 40000)
        if state["soil"] < 33:
            watering.insert(0, {"ts": ts, "trigger": "auto", "duration": 6, "soil_before": round(state["soil"], 1), "soil_after": round(state["soil"] + 18, 1)})
            state["soil"] += 18
        readings.append({"id": DEVICE, "ts": ts, "soil": round(state["soil"], 1), "temp": round(temp, 1), "hum": round(hum), "light": round(light),
                         "tank": 80, "pump": False, "mode": "auto"})
    alerts.append({"ts": now() - 7200, "type": "offline", "message": "Perangkat sempat offline 2 menit lalu tersambung kembali."})
    del watering[100:]


def auth(x_api_key: str = Header(default="")):
    if x_api_key != API_KEY:
        raise HTTPException(401, "Kunci akses salah")


app = FastAPI(title="SmartPlant mock API")


def device(did):
    if did != DEVICE:
        raise HTTPException(404, "Perangkat tidak dikenal")


@app.get("/api/devices/{did}/latest", dependencies=[Depends(auth)])
def latest(did: str):
    device(did)
    with lock:
        r = dict(readings[-1])
        r.update(online=state["online"], status=state["status"], valid=True, mode=state["mode"], pump=state["pump"], soil=round(state["soil"], 1))
        return r


@app.get("/api/devices/{did}/readings", dependencies=[Depends(auth)])
def get_readings(did: str, minutes: int = 60):
    device(did)
    since = now() - minutes * 60
    with lock:
        pts = [r for r in readings if r["ts"] >= since]
    step = max(1, len(pts) // 300)  # batasi jumlah titik
    return pts[::step]


@app.get("/api/devices/{did}/watering", dependencies=[Depends(auth)])
def get_watering(did: str, limit: int = 10):
    device(did)
    with lock:
        return watering[:limit]


@app.get("/api/devices/{did}/alerts", dependencies=[Depends(auth)])
def get_alerts(did: str, limit: int = 10):
    device(did)
    with lock:
        return alerts[:limit]


@app.get("/api/devices/{did}/settings", dependencies=[Depends(auth)])
def get_settings(did: str):
    device(did)
    return settings


@app.get("/api/profiles", dependencies=[Depends(auth)])
def get_profiles():
    return PROFILES


class Cmd(BaseModel):
    cmd: str
    duration: int | None = None
    value: str | None = None
    soil_low: float | None = None
    soil_critical: float | None = None
    soil_target: float | None = None
    source: str | None = None


@app.post("/api/devices/{did}/cmd", dependencies=[Depends(auth)])
def post_cmd(did: str, c: Cmd):
    device(did)
    with lock:
        if c.cmd == "water":
            if state["status"] == "tank_empty":
                raise HTTPException(409, "Tandon kosong, pompa terkunci")
            if not c.duration or not 1 <= c.duration <= 30:
                raise HTTPException(422, "duration harus 1 sampai 30 detik")
            start_water(c.duration, c.source or "manual")
        elif c.cmd == "mode":
            if c.value not in ("auto", "manual"):
                raise HTTPException(422, "value harus auto atau manual")
            state["mode"] = c.value
        elif c.cmd == "set":
            new = {k: getattr(c, k) for k in ("soil_low", "soil_critical", "soil_target") if getattr(c, k) is not None}
            merged = {**settings, **new}
            if not 0 < merged["soil_critical"] < merged["soil_low"] < merged["soil_target"] <= 100:
                raise HTTPException(422, "Urutan harus: kritis < siram < target")
            settings.update(new)
        else:
            raise HTTPException(422, "cmd tidak dikenal")
    return {"ok": True}


class Prof(BaseModel):
    name: str


@app.post("/api/devices/{did}/profile", dependencies=[Depends(auth)])
def set_profile(did: str, p: Prof):
    device(did)
    match = next((x for x in PROFILES if x["name"].lower() == p.name.lower()), None)
    if not match:
        raise HTTPException(404, "Profil tidak ditemukan")
    with lock:
        settings.update(profile=match["name"], soil_low=match["soil_low"], soil_critical=match["soil_critical"], soil_target=match["soil_target"])
    return settings


app.mount("/", StaticFiles(directory=ROOT / "dashboard", html=True), name="dashboard")

if __name__ == "__main__":
    seed()
    readings.append(tick())
    threading.Thread(target=loop, daemon=True).start()
    print(f"Mock API jalan. Dashboard: http://127.0.0.1:8000/  kunci akses: {API_KEY}")
    uvicorn.run(app, host="127.0.0.1", port=8000, log_level="warning")
