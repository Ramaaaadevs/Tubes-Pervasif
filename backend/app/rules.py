"""Aturan konteks (status tanaman, pengaman tandon, tunda siang terik)."""
from __future__ import annotations

HEAT_TEMP_C = 32.0
HEAT_LIGHT_LUX = 30000.0


def evaluate_status(reading: dict, settings: dict, is_valid: bool) -> str:
    """Tentukan status perangkat sesuai kontrak docs/api-contract.md.

    Nilai kembali: 'ok' | 'watering' | 'deferred_heat' | 'tank_empty' | 'sensor_error'
    """
    tank = reading.get("tank")
    tank_min = float(settings.get("tank_min", 15.0))
    if tank is not None and tank < tank_min:
        return "tank_empty"

    if not is_valid or reading.get("soil") is None:
        return "sensor_error"

    if reading.get("pump"):
        return "watering"

    soil = float(reading["soil"])
    soil_low = float(settings.get("soil_low", 35.0))
    soil_critical = float(settings.get("soil_critical", 20.0))
    temp = reading.get("temp")
    light = reading.get("light")

    # Tunda siram hanya jika kering normal (bukan kritis) saat siang sangat terik
    if soil_critical <= soil < soil_low:
        is_hot = temp is not None and float(temp) > HEAT_TEMP_C
        is_bright = light is not None and float(light) > HEAT_LIGHT_LUX
        if is_hot and is_bright:
            return "deferred_heat"

    return "ok"


def is_tank_empty(latest_reading: dict | None, settings: dict) -> bool:
    if not latest_reading:
        return False
    tank = latest_reading.get("tank")
    if tank is None:
        return False
    return float(tank) < float(settings.get("tank_min", 15.0))
