"""REST API SmartPlantCare (sesuai docs/api-contract.md).

Jalankan dari folder backend:
    uvicorn app.main:app --host 0.0.0.0 --port 8000
Dashboard web tersedia di http://127.0.0.1:8000/
"""
from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager
from pathlib import Path

from dotenv import load_dotenv
from fastapi import Depends, FastAPI, Header, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel
from sqlalchemy.orm import Session

from app import db, mqtt_sub, rules, validation

ROOT = Path(__file__).resolve().parent.parent.parent
load_dotenv(ROOT / "backend" / ".env")
logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s %(levelname)s %(message)s")
log = logging.getLogger("api")

API_KEY = os.getenv("API_KEY", "").strip()
DEFAULT_DEVICE = os.getenv("DEVICE_ID", "plant01").strip() or "plant01"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db(DEFAULT_DEVICE)
    if not API_KEY:
        log.warning("API_KEY kosong di backend/.env — endpoint /api/* akan menolak semua request (401).")
    mqtt_sub.start_mqtt()
    yield
    mqtt_sub.stop_mqtt()


app = FastAPI(title="SmartPlantCare API", lifespan=lifespan)


def require_api_key(x_api_key: str = Header(default="")) -> None:
    if not API_KEY or x_api_key != API_KEY:
        raise HTTPException(status_code=401, detail="Kunci akses salah")


@app.get("/health")
def health():
    return {"ok": True, "mqtt_connected": mqtt_sub.is_connected(), "device": DEFAULT_DEVICE}


@app.get("/api/devices/{did}/latest", dependencies=[Depends(require_api_key)])
def get_latest(did: str, session: Session = Depends(db.get_db)):
    s = db.ensure_settings(session, did)
    latest = db.fetch_latest_reading(session, did)
    if latest is None:
        return {
            "id": did,
            "ts": int(time.time()),
            "soil": None,
            "temp": None,
            "hum": None,
            "light": None,
            "tank": None,
            "pump": False,
            "mode": s.mode,
            "online": mqtt_sub.is_online(did),
            "status": "ok",
            "valid": False,
        }
    out = latest.to_dict()
    out["mode"] = out.get("mode") or s.mode
    out["online"] = mqtt_sub.is_online(did)
    return out


@app.get("/api/devices/{did}/readings", dependencies=[Depends(require_api_key)])
def get_readings(did: str, minutes: int = 60, session: Session = Depends(db.get_db)):
    since = int(time.time()) - max(1, min(minutes, 10080)) * 60
    return db.fetch_readings_since(session, did, since, max_points=300)


@app.get("/api/devices/{did}/watering", dependencies=[Depends(require_api_key)])
def get_watering(did: str, limit: int = 10, session: Session = Depends(db.get_db)):
    return db.fetch_watering(session, did, limit=limit)


@app.get("/api/devices/{did}/alerts", dependencies=[Depends(require_api_key)])
def get_alerts(did: str, limit: int = 10, session: Session = Depends(db.get_db)):
    return db.fetch_alerts(session, did, limit=limit)


@app.get("/api/devices/{did}/settings", dependencies=[Depends(require_api_key)])
def get_settings(did: str, session: Session = Depends(db.get_db)):
    return db.ensure_settings(session, did).to_dict()


@app.get("/api/profiles", dependencies=[Depends(require_api_key)])
def get_profiles(session: Session = Depends(db.get_db)):
    return db.fetch_profiles(session)


class ProfileBody(BaseModel):
    name: str


@app.post("/api/devices/{did}/profile", dependencies=[Depends(require_api_key)])
def set_profile(did: str, body: ProfileBody, session: Session = Depends(db.get_db)):
    profiles = db.fetch_profiles(session)
    match = next((p for p in profiles if p["name"].lower() == body.name.strip().lower()), None)
    if not match:
        raise HTTPException(status_code=404, detail="Profil tidak ditemukan")

    s = db.ensure_settings(session, did)
    s.profile = match["name"]
    s.soil_low = match["soil_low"]
    s.soil_critical = match["soil_critical"]
    s.soil_target = match["soil_target"]
    s.updated_at = int(time.time())
    session.commit()

    mqtt_sub.publish_cmd(
        did,
        {
            "cmd": "set",
            "soil_low": s.soil_low,
            "soil_critical": s.soil_critical,
            "soil_target": s.soil_target,
            "source": "profile",
        },
    )
    return s.to_dict()


class CmdBody(BaseModel):
    cmd: str
    duration: int | None = None
    value: str | None = None
    soil_low: float | None = None
    soil_critical: float | None = None
    soil_target: float | None = None
    source: str | None = None


@app.post("/api/devices/{did}/cmd", dependencies=[Depends(require_api_key)])
def post_cmd(did: str, body: CmdBody, session: Session = Depends(db.get_db)):
    s = db.ensure_settings(session, did)
    source = (body.source or "manual").strip() or "manual"

    if body.cmd == "water":
        ok, err = validation.validate_water_duration(body.duration)
        if not ok:
            raise HTTPException(status_code=422, detail=err)

        latest = db.fetch_latest_reading(session, did)
        latest_dict = latest.to_dict() if latest else None
        if rules.is_tank_empty(latest_dict, s.to_dict()):
            raise HTTPException(status_code=409, detail="Tandon kosong, pompa terkunci")

        payload = {"cmd": "water", "duration": int(body.duration), "source": source}
        sent = mqtt_sub.publish_cmd(did, payload)
        # Simpan event permintaan bila MQTT terkirim (atau tandai queued jika offline)
        soil_before = latest.soil if latest else None
        if sent:
            db.save_watering(session, did, source, int(body.duration), soil_before, None)
        return {"ok": True, "mqtt_sent": sent}

    if body.cmd == "mode":
        if body.value not in ("auto", "manual"):
            raise HTTPException(status_code=422, detail="value harus auto atau manual")
        s.mode = body.value
        s.updated_at = int(time.time())
        session.commit()
        sent = mqtt_sub.publish_cmd(did, {"cmd": "mode", "value": body.value, "source": source})
        return {"ok": True, "mode": s.mode, "mqtt_sent": sent}

    if body.cmd == "set":
        c = s.soil_critical if body.soil_critical is None else body.soil_critical
        lo = s.soil_low if body.soil_low is None else body.soil_low
        hi = s.soil_target if body.soil_target is None else body.soil_target
        ok, err = validation.validate_thresholds(c, lo, hi)
        if not ok:
            raise HTTPException(status_code=422, detail=err)

        s.soil_critical = float(c)
        s.soil_low = float(lo)
        s.soil_target = float(hi)
        s.updated_at = int(time.time())
        session.commit()
        sent = mqtt_sub.publish_cmd(
            did,
            {
                "cmd": "set",
                "soil_low": s.soil_low,
                "soil_critical": s.soil_critical,
                "soil_target": s.soil_target,
                "source": source,
            },
        )
        return {"ok": True, "settings": s.to_dict(), "mqtt_sent": sent}

    raise HTTPException(status_code=422, detail="cmd tidak dikenal")


# Mount dashboard static files paling akhir agar route /api/* didahulukan
DASHBOARD_DIR = ROOT / "dashboard"
if DASHBOARD_DIR.is_dir():
    app.mount("/", StaticFiles(directory=str(DASHBOARD_DIR), html=True), name="dashboard")
