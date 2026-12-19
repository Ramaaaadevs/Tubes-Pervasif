"""Validasi data telemetri sensor dan perintah kontrol pompa."""
from __future__ import annotations

import math
import time
from collections import deque

# Simpan jejak soil terakhir per perangkat untuk deteksi nilai macet (stuck sensor)
_recent_soil: dict[str, deque[float]] = {}
_last_valid_soil: dict[str, float] = {}


def _is_finite_num(val) -> bool:
    if isinstance(val, bool) or val is None:
        return False
    try:
        f = float(val)
    except (TypeError, ValueError):
        return False
    return math.isfinite(f)


def validate_telemetry(payload: dict, device_id: str) -> tuple[dict, bool, list[str]]:
    """Normalisasi & validasi satu paket telemetri MQTT.

    Mengembalikan: (normalized_dict, is_valid, reasons)
    """
    reasons: list[str] = []
    now = int(time.time())

    ts_raw = payload.get("ts")
    ts = int(ts_raw) if _is_finite_num(ts_raw) and 1_600_000_000 <= int(ts_raw) <= now + 86400 else now

    # Soil (%)
    soil = None
    soil_raw = int(payload["soil_raw"]) if _is_finite_num(payload.get("soil_raw")) else None
    if _is_finite_num(payload.get("soil")):
        s_val = float(payload["soil"])
        if 0.0 <= s_val <= 100.0:
            soil = round(s_val, 1)
        else:
            reasons.append(f"soil di luar rentang 0-100 ({s_val})")
    elif payload.get("soil") is not None:
        reasons.append("soil bukan angka valid")
    else:
        reasons.append("soil kosong")

    if soil_raw is not None and (soil_raw <= 10 or soil_raw >= 4090):
        reasons.append(f"soil_raw ekstrem ({soil_raw})")
        soil = None

    # Deteksi lonjakan ekstrem / sensor macet
    if soil is not None:
        prev = _last_valid_soil.get(device_id)
        if prev is not None and abs(soil - prev) > 65.0 and not bool(payload.get("buffered", False)):
            reasons.append(f"lonjakan soil tidak wajar ({prev}% -> {soil}%)")
        buf = _recent_soil.setdefault(device_id, deque(maxlen=20))
        buf.append(soil)
        if len(buf) == 20 and (max(buf) - min(buf)) < 0.01 and soil in (0.0, 100.0):
            reasons.append("nilai tanah macet di batas ekstrem")
        _last_valid_soil[device_id] = soil

    # Temp (C) & Hum (%)
    temp = None
    hum = None
    t_raw = payload.get("temp")
    h_raw = payload.get("hum")
    if _is_finite_num(t_raw) and _is_finite_num(h_raw):
        t_val = float(t_raw)
        h_val = float(h_raw)
        if t_val == 0.0 and h_val == 0.0:
            reasons.append("DHT22 mengirim 0.0/0.0 (cek kabel/polaritas)")
        else:
            if -10.0 <= t_val <= 60.0:
                temp = round(t_val, 1)
            else:
                reasons.append(f"temp di luar rentang ({t_val})")
            if 0.0 <= h_val <= 100.0:
                hum = round(h_val, 1)
            else:
                reasons.append(f"hum di luar rentang ({h_val})")
    elif t_raw is not None or h_raw is not None:
        reasons.append("data suhu/kelembapan tidak valid")

    # Light (lux atau persen dari LDR)
    light = None
    if _is_finite_num(payload.get("light")):
        l_val = float(payload["light"])
        if 0.0 <= l_val <= 200_000.0:
            light = round(l_val, 1)
        else:
            reasons.append(f"light di luar rentang ({l_val})")

    # Tank (% 0-100, atau boolean kompatibilitas lama)
    tank = None
    tank_raw = payload.get("tank")
    if isinstance(tank_raw, bool):
        tank = 80.0 if tank_raw else 0.0
    elif _is_finite_num(tank_raw):
        tk_val = float(tank_raw)
        if 0.0 <= tk_val <= 100.0:
            tank = round(tk_val, 1)
        else:
            reasons.append(f"tank di luar rentang ({tk_val})")

    mode = str(payload.get("mode", "auto")).lower()
    if mode not in ("auto", "manual"):
        mode = "auto"

    normalized = {
        "device_id": device_id,
        "ts": ts,
        "soil": soil,
        "soil_raw": soil_raw,
        "temp": temp,
        "hum": hum,
        "light": light,
        "tank": tank,
        "pump": bool(payload.get("pump", False)),
        "mode": mode,
        "buffered": bool(payload.get("buffered", False)),
    }
    # Paket dianggap valid bila setidaknya pembacaan tanah (soil) valid
    is_valid = soil is not None and not any(
        r.startswith("lonjakan") or r.startswith("nilai tanah macet") for r in reasons
    )
    return normalized, is_valid, reasons


def validate_thresholds(soil_critical: float, soil_low: float, soil_target: float) -> tuple[bool, str]:
    if not all(_is_finite_num(v) for v in (soil_critical, soil_low, soil_target)):
        return False, "Semua ambang harus berupa angka valid"
    c, lo, hi = float(soil_critical), float(soil_low), float(soil_target)
    if not (0 < c < lo < hi <= 100):
        return False, "Urutan harus: 0 < kritis < siram < target ≤ 100"
    return True, ""


def validate_water_duration(duration) -> tuple[bool, str]:
    if not isinstance(duration, int) or isinstance(duration, bool):
        try:
            duration = int(duration)
        except (TypeError, ValueError):
            return False, "duration harus angka bulat 1 sampai 30 detik"
    if not (1 <= duration <= 30):
        return False, "duration harus 1 sampai 30 detik"
    return True, ""
