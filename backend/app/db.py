"""Layer database SQLite (SQLAlchemy) untuk SmartPlantCare."""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Iterator

from dotenv import load_dotenv
from sqlalchemy import (
    Boolean,
    Column,
    Float,
    Integer,
    String,
    create_engine,
    desc,
    select,
)
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

DB_PATH = os.getenv("DB_PATH", "plant.db")
if DB_PATH != ":memory:" and not os.path.isabs(DB_PATH):
    DB_PATH = str(Path(__file__).resolve().parent.parent / DB_PATH)

DATABASE_URL = f"sqlite:///{DB_PATH}"

engine = create_engine(
    DATABASE_URL,
    connect_args={"check_same_thread": False},
    future=True,
)
SessionLocal = sessionmaker(bind=engine, autoflush=False, autocommit=False, expire_on_commit=False)

DEFAULT_PROFILES = [
    {"name": "Tanaman hias umum", "soil_low": 35.0, "soil_critical": 20.0, "soil_target": 60.0},
    {"name": "Sukulen (tahan kering)", "soil_low": 20.0, "soil_critical": 10.0, "soil_target": 40.0},
    {"name": "Sayuran (butuh lembap)", "soil_low": 45.0, "soil_critical": 30.0, "soil_target": 70.0},
]


class Base(DeclarativeBase):
    pass


class Reading(Base):
    __tablename__ = "readings"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(String(64), index=True, nullable=False)
    ts = Column(Integer, index=True, nullable=False)
    soil = Column(Float, nullable=True)
    soil_raw = Column(Integer, nullable=True)
    temp = Column(Float, nullable=True)
    hum = Column(Float, nullable=True)
    light = Column(Float, nullable=True)
    tank = Column(Float, nullable=True)
    pump = Column(Boolean, default=False, nullable=False)
    mode = Column(String(16), default="auto", nullable=False)
    buffered = Column(Boolean, default=False, nullable=False)
    valid = Column(Boolean, default=True, nullable=False)
    status = Column(String(32), default="ok", nullable=False)
    error_reason = Column(String(255), nullable=True)

    def to_dict(self) -> dict:
        return {
            "id": self.device_id,
            "ts": self.ts,
            "soil": self.soil,
            "soil_raw": self.soil_raw,
            "temp": self.temp,
            "hum": self.hum,
            "light": self.light,
            "tank": self.tank,
            "pump": bool(self.pump),
            "mode": self.mode,
            "buffered": bool(self.buffered),
            "valid": bool(self.valid),
            "status": self.status,
        }


class WateringEvent(Base):
    __tablename__ = "watering"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(String(64), index=True, nullable=False)
    ts = Column(Integer, index=True, nullable=False)
    trigger = Column(String(32), nullable=False)
    duration = Column(Integer, nullable=False)
    soil_before = Column(Float, nullable=True)
    soil_after = Column(Float, nullable=True)

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "trigger": self.trigger,
            "duration": self.duration,
            "soil_before": self.soil_before,
            "soil_after": self.soil_after,
        }


class AlertEvent(Base):
    __tablename__ = "alerts"

    id = Column(Integer, primary_key=True, autoincrement=True)
    device_id = Column(String(64), index=True, nullable=False)
    ts = Column(Integer, index=True, nullable=False)
    type = Column(String(32), nullable=False)
    message = Column(String(255), nullable=False)

    def to_dict(self) -> dict:
        return {
            "ts": self.ts,
            "type": self.type,
            "message": self.message,
        }


class PlantProfile(Base):
    __tablename__ = "profiles"

    name = Column(String(64), primary_key=True)
    soil_low = Column(Float, nullable=False)
    soil_critical = Column(Float, nullable=False)
    soil_target = Column(Float, nullable=False)

    def to_dict(self) -> dict:
        return {
            "name": self.name,
            "soil_low": self.soil_low,
            "soil_critical": self.soil_critical,
            "soil_target": self.soil_target,
        }


class DeviceSettings(Base):
    __tablename__ = "settings"

    device_id = Column(String(64), primary_key=True)
    soil_low = Column(Float, nullable=False, default=35.0)
    soil_critical = Column(Float, nullable=False, default=20.0)
    soil_target = Column(Float, nullable=False, default=60.0)
    tank_min = Column(Float, nullable=False, default=15.0)
    mode = Column(String(16), nullable=False, default="auto")
    profile = Column(String(64), nullable=False, default="Tanaman hias umum")
    updated_at = Column(Integer, nullable=False, default=lambda: int(time.time()))

    def to_dict(self) -> dict:
        return {
            "soil_low": self.soil_low,
            "soil_critical": self.soil_critical,
            "soil_target": self.soil_target,
            "tank_min": self.tank_min,
            "profile": self.profile,
        }


def init_db(default_device: str = "plant01") -> None:
    Base.metadata.create_all(bind=engine)
    with SessionLocal() as db:
        for p in DEFAULT_PROFILES:
            if db.get(PlantProfile, p["name"]) is None:
                db.add(PlantProfile(**p))
        if db.get(DeviceSettings, default_device) is None:
            p0 = DEFAULT_PROFILES[0]
            db.add(
                DeviceSettings(
                    device_id=default_device,
                    soil_low=p0["soil_low"],
                    soil_critical=p0["soil_critical"],
                    soil_target=p0["soil_target"],
                    tank_min=15.0,
                    mode="auto",
                    profile=p0["name"],
                    updated_at=int(time.time()),
                )
            )
        db.commit()


def get_db() -> Iterator[Session]:
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def ensure_settings(db: Session, device_id: str) -> DeviceSettings:
    s = db.get(DeviceSettings, device_id)
    if s is None:
        p0 = DEFAULT_PROFILES[0]
        s = DeviceSettings(
            device_id=device_id,
            soil_low=p0["soil_low"],
            soil_critical=p0["soil_critical"],
            soil_target=p0["soil_target"],
            tank_min=15.0,
            mode="auto",
            profile=p0["name"],
            updated_at=int(time.time()),
        )
        db.add(s)
        db.commit()
        db.refresh(s)
    return s


def save_reading(db: Session, data: dict) -> Reading:
    row = Reading(**data)
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def save_watering(
    db: Session,
    device_id: str,
    trigger: str,
    duration: int,
    soil_before: float | None,
    soil_after: float | None,
    ts: int | None = None,
) -> WateringEvent:
    row = WateringEvent(
        device_id=device_id,
        ts=int(ts or time.time()),
        trigger=trigger,
        duration=int(duration),
        soil_before=soil_before,
        soil_after=soil_after,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def save_alert(
    db: Session,
    device_id: str,
    alert_type: str,
    message: str,
    ts: int | None = None,
) -> AlertEvent:
    row = AlertEvent(
        device_id=device_id,
        ts=int(ts or time.time()),
        type=alert_type,
        message=message[:255],
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    return row


def fetch_latest_reading(db: Session, device_id: str) -> Reading | None:
    stmt = (
        select(Reading)
        .where(Reading.device_id == device_id)
        .order_by(desc(Reading.ts), desc(Reading.id))
        .limit(1)
    )
    return db.execute(stmt).scalar_one_or_none()


def fetch_readings_since(db: Session, device_id: str, since_ts: int, max_points: int = 300) -> list[dict]:
    stmt = (
        select(Reading)
        .where(Reading.device_id == device_id, Reading.valid.is_(True), Reading.ts >= since_ts)
        .order_by(Reading.ts.asc(), Reading.id.asc())
    )
    rows = db.execute(stmt).scalars().all()
    if len(rows) <= max_points:
        return [r.to_dict() for r in rows]
    step = max(1, len(rows) // max_points)
    sampled = rows[::step]
    if sampled[-1].id != rows[-1].id:
        sampled.append(rows[-1])
    return [r.to_dict() for r in sampled]


def fetch_watering(db: Session, device_id: str, limit: int = 10) -> list[dict]:
    stmt = (
        select(WateringEvent)
        .where(WateringEvent.device_id == device_id)
        .order_by(desc(WateringEvent.ts), desc(WateringEvent.id))
        .limit(max(1, min(limit, 100)))
    )
    return [r.to_dict() for r in db.execute(stmt).scalars().all()]


def fetch_alerts(db: Session, device_id: str, limit: int = 10) -> list[dict]:
    stmt = (
        select(AlertEvent)
        .where(AlertEvent.device_id == device_id)
        .order_by(desc(AlertEvent.ts), desc(AlertEvent.id))
        .limit(max(1, min(limit, 100)))
    )
    return [r.to_dict() for r in db.execute(stmt).scalars().all()]


def fetch_profiles(db: Session) -> list[dict]:
    rows = db.execute(select(PlantProfile)).scalars().all()
    return [p.to_dict() for p in rows]
