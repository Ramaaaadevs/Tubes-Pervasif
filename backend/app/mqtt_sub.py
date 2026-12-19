"""Subscriber & publisher MQTT (HiveMQ Cloud TLS / broker lokal)."""
from __future__ import annotations

import json
import logging
import os
import ssl
import threading
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

from app import db, notifier, rules, validation

load_dotenv(Path(__file__).resolve().parent.parent / ".env")
log = logging.getLogger("mqtt_sub")

MQTT_HOST = os.getenv("MQTT_HOST", "").strip()
MQTT_PORT = int(os.getenv("MQTT_PORT", "8883"))
MQTT_USER = os.getenv("MQTT_USER", "").strip()
MQTT_PASS = os.getenv("MQTT_PASS", "").strip()
DEVICE_ID = os.getenv("DEVICE_ID", "plant01").strip() or "plant01"

_lock = threading.Lock()
_online_state: dict[str, bool] = {}
_last_seen: dict[str, int] = {}
_last_status: dict[str, str] = {}
_last_alert_ts: dict[tuple[str, str], float] = {}
_client: mqtt.Client | None = None

ALERT_COOLDOWN_S = {
    "tank_empty": 600,
    "sensor_error": 600,
    "deferred_heat": 900,
    "offline": 300,
}


def is_online(device_id: str) -> bool:
    with _lock:
        if device_id in _online_state:
            return _online_state[device_id]
        last = _last_seen.get(device_id, 0)
        return (time.time() - last) < 60 if last else False


def get_last_status(device_id: str) -> str:
    with _lock:
        return _last_status.get(device_id, "ok")


def is_connected() -> bool:
    return _client is not None and _client.is_connected()


def _record_alert_once(session, device_id: str, alert_type: str, message: str) -> None:
    key = (device_id, alert_type)
    now = time.time()
    cooldown = ALERT_COOLDOWN_S.get(alert_type, 300)
    if now - _last_alert_ts.get(key, 0.0) < cooldown:
        return
    _last_alert_ts[key] = now
    db.save_alert(session, device_id, alert_type, message)


def _handle_status(device_id: str, raw_payload: str) -> None:
    val = raw_payload.strip().lower()
    if val.startswith("{"):
        try:
            obj = json.loads(val)
            val = "online" if obj.get("online", True) else "offline"
        except json.JSONDecodeError:
            pass
    online = val in ("online", "1", "true", "up")
    with _lock:
        prev = _online_state.get(device_id)
        _online_state[device_id] = online
        if online:
            _last_seen[device_id] = int(time.time())

    if prev is not None and prev != online:
        with db.SessionLocal() as session:
            if online:
                db.save_alert(session, device_id, "offline", "Perangkat online kembali, sinkronisasi dimulai.")
                notifier.notify_online()
            else:
                _record_alert_once(session, device_id, "offline", "Perangkat terputus dari broker MQTT.")
                notifier.notify_offline()


def _handle_event(device_id: str, raw_payload: str) -> None:
    try:
        ev = json.loads(raw_payload)
    except json.JSONDecodeError:
        log.warning("Event JSON tidak valid dari %s", device_id)
        return

    ev_type = str(ev.get("type", "")).lower()
    ts = int(ev.get("ts") or time.time())
    with db.SessionLocal() as session:
        if ev_type == "watering":
            trigger = str(ev.get("trigger", "auto"))
            duration = int(ev.get("duration", 0))
            soil_before = ev.get("soil_before")
            soil_after = ev.get("soil_after")
            db.save_watering(session, device_id, trigger, duration, soil_before, soil_after, ts=ts)
            notifier.notify_watered(trigger=trigger, duration=duration, soil_before=soil_before, soil_after=soil_after)
        elif ev_type in ("tank_empty", "sensor_error", "deferred_heat", "offline"):
            msg = str(ev.get("message") or ev_type)
            _record_alert_once(session, device_id, ev_type, msg)
            if ev_type == "tank_empty":
                notifier.notify_tank_empty(ev.get("tank"))
            elif ev_type == "sensor_error":
                notifier.notify_sensor_error(msg)
            elif ev_type == "deferred_heat":
                notifier.notify_deferred(ev.get("soil"), ev.get("temp"), ev.get("light"))


def _handle_telemetry(device_id: str, raw_payload: str) -> None:
    try:
        payload = json.loads(raw_payload)
    except json.JSONDecodeError:
        log.warning("Telemetry JSON tidak valid dari %s", device_id)
        return

    normalized, is_valid, reasons = validation.validate_telemetry(payload, device_id)
    with db.SessionLocal() as session:
        settings_row = db.ensure_settings(session, device_id)
        status = rules.evaluate_status(normalized, settings_row.to_dict(), is_valid)
        normalized["valid"] = is_valid
        normalized["status"] = status
        normalized["error_reason"] = "; ".join(reasons) if reasons else None
        db.save_reading(session, normalized)

        with _lock:
            _online_state[device_id] = True
            _last_seen[device_id] = int(time.time())
            prev_status = _last_status.get(device_id)
            _last_status[device_id] = status

        if not normalized["buffered"]:
            if status == "tank_empty" and prev_status != "tank_empty":
                _record_alert_once(session, device_id, "tank_empty", "Tandon hampir kosong, pompa dikunci.")
                notifier.notify_tank_empty(normalized.get("tank"))
            elif status == "sensor_error" and prev_status != "sensor_error":
                msg = normalized["error_reason"] or "Data sensor tidak valid"
                _record_alert_once(session, device_id, "sensor_error", msg)
                notifier.notify_sensor_error(msg)
            elif status == "deferred_heat" and prev_status != "deferred_heat":
                _record_alert_once(session, device_id, "deferred_heat", "Tanah mulai kering tapi siang terik, siram ditunda.")
                notifier.notify_deferred(normalized.get("soil"), normalized.get("temp"), normalized.get("light"))


def _on_connect(client: mqtt.Client, userdata, flags, reason_code, properties):
    if reason_code == 0:
        log.info("Terhubung ke MQTT broker %s:%s", MQTT_HOST, MQTT_PORT)
        client.subscribe("plant/+/telemetry", qos=1)
        client.subscribe("plant/+/status", qos=1)
        client.subscribe("plant/+/event", qos=1)
    else:
        log.warning("Gagal koneksi MQTT (reason_code=%s)", reason_code)


def _on_message(client: mqtt.Client, userdata, msg: mqtt.MQTTMessage):
    parts = msg.topic.split("/")
    if len(parts) != 3 or parts[0] != "plant":
        return
    device_id, kind = parts[1], parts[2]
    text = msg.payload.decode("utf-8", errors="replace")
    try:
        if kind == "telemetry":
            _handle_telemetry(device_id, text)
        elif kind == "status":
            _handle_status(device_id, text)
        elif kind == "event":
            _handle_event(device_id, text)
    except Exception:
        log.exception("Error memproses topik %s", msg.topic)


def publish_cmd(device_id: str, payload: dict) -> bool:
    """Kirim perintah JSON ke topik plant/{device_id}/cmd."""
    if _client is None or not _client.is_connected():
        log.warning("MQTT belum terhubung, perintah tidak terkirim: %s", payload)
        return False
    topic = f"plant/{device_id}/cmd"
    info = _client.publish(topic, json.dumps(payload), qos=1)
    return info.rc == mqtt.MQTT_ERR_SUCCESS


def start_mqtt() -> bool:
    """Mulai client MQTT background. Aman dipanggil meski .env belum diisi."""
    global _client
    if not MQTT_HOST:
        log.warning("MQTT_HOST kosong di backend/.env — API tetap jalan tanpa koneksi broker.")
        return False

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    if MQTT_USER:
        client.username_pw_set(MQTT_USER, MQTT_PASS)
    if MQTT_PORT == 8883:
        client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)

    client.on_connect = _on_connect
    client.on_message = _on_message
    client.reconnect_delay_set(min_delay=2, max_delay=30)

    try:
        client.connect_async(MQTT_HOST, MQTT_PORT, keepalive=60)
        client.loop_start()
        _client = client
        return True
    except Exception:
        log.exception("Tidak bisa memulai koneksi MQTT ke %s:%s", MQTT_HOST, MQTT_PORT)
        return False


def stop_mqtt() -> None:
    global _client
    if _client is not None:
        try:
            _client.loop_stop()
            _client.disconnect()
        except Exception:
            pass
        _client = None
