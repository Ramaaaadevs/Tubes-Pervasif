"""Simulator perangkat ESP32 SmartPlantCare (kompatibel HiveMQ Cloud TLS & broker lokal).

Jalankan dari root repo:
    python3 scripts/simulate.py
Mengirim telemetri ke plant/{id}/telemetry, status LWT ke plant/{id}/status,
serta mendengarkan perintah water/mode/set di plant/{id}/cmd.
"""
import json
import math
import os
import random
import ssl
import time
from pathlib import Path

import paho.mqtt.client as mqtt
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parent.parent / "backend" / ".env")

MQTT_HOST = os.getenv("MQTT_HOST", "localhost").strip() or "localhost"
MQTT_PORT = int(os.getenv("MQTT_PORT", "1883"))
MQTT_USER = os.getenv("MQTT_USER", "").strip()
MQTT_PASS = os.getenv("MQTT_PASS", "").strip()
DEVICE_ID = os.getenv("DEVICE_ID", "plant01").strip() or "plant01"

state = {
    "soil": 52.0,
    "tank": 80.0,
    "pump": False,
    "pump_until": 0,
    "mode": "auto",
    "soil_low": 35.0,
    "soil_critical": 20.0,
    "soil_target": 60.0,
    "trigger": "auto",
    "soil_before": 52.0,
}

TOPIC_TEL = f"plant/{DEVICE_ID}/telemetry"
TOPIC_STATUS = f"plant/{DEVICE_ID}/status"
TOPIC_EVENT = f"plant/{DEVICE_ID}/event"
TOPIC_CMD = f"plant/{DEVICE_ID}/cmd"


def on_connect(client, userdata, flags, reason_code, properties):
    print(f"[SIM] Terhubung ke {MQTT_HOST}:{MQTT_PORT} (rc={reason_code})")
    client.publish(TOPIC_STATUS, "online", qos=1, retain=True)
    client.subscribe(TOPIC_CMD, qos=1)


def on_message(client, userdata, msg):
    try:
        cmd = json.loads(msg.payload.decode("utf-8"))
    except Exception:
        return
    name = cmd.get("cmd")
    if name == "water" and not state["pump"]:
        dur = max(1, min(int(cmd.get("duration", 5)), 30))
        state["pump"] = True
        state["pump_until"] = time.time() + dur
        state["trigger"] = cmd.get("source", "manual")
        state["soil_before"] = round(state["soil"], 1)
        print(f"[SIM] CMD water {dur}s ({state['trigger']})")
    elif name == "mode" and cmd.get("value") in ("auto", "manual"):
        state["mode"] = cmd["value"]
        print(f"[SIM] CMD mode -> {state['mode']}")
    elif name == "set":
        for k in ("soil_low", "soil_critical", "soil_target"):
            if k in cmd:
                state[k] = float(cmd[k])
        print(f"[SIM] CMD set -> low={state['soil_low']} crit={state['soil_critical']} tgt={state['soil_target']}")


client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
if MQTT_USER:
    client.username_pw_set(MQTT_USER, MQTT_PASS)
if MQTT_PORT == 8883:
    client.tls_set(tls_version=ssl.PROTOCOL_TLS_CLIENT)
client.will_set(TOPIC_STATUS, "offline", qos=1, retain=True)
client.on_connect = on_connect
client.on_message = on_message
client.connect(MQTT_HOST, MQTT_PORT, keepalive=60)
client.loop_start()

try:
    while True:
        ts = int(time.time())
        hour = (ts % 86400) / 3600 + 7
        sun = max(0.0, math.sin((hour - 6) / 12 * math.pi))
        temp = round(25 + 8 * sun + random.uniform(-0.4, 0.4), 1)
        hum = round(55 - 15 * sun + random.uniform(-2, 2))
        light = round(200 + 34000 * sun * random.uniform(0.85, 1.0))

        if state["pump"]:
            state["soil"] = min(100.0, state["soil"] + 2.6)
            state["tank"] = max(0.0, state["tank"] - 1.2)
            if time.time() >= state["pump_until"] or state["soil"] >= state["soil_target"]:
                state["pump"] = False
                ev = {
                    "type": "watering",
                    "ts": ts,
                    "trigger": state["trigger"],
                    "duration": 6,
                    "soil_before": state["soil_before"],
                    "soil_after": round(state["soil"], 1),
                    "message": "Penyiraman simulasi selesai.",
                }
                client.publish(TOPIC_EVENT, json.dumps(ev), qos=1)
        else:
            state["soil"] = max(5.0, state["soil"] - random.uniform(0.2, 0.9))

        soil_raw = int(3200 - (state["soil"] / 100.0) * (3200 - 1300))
        payload = {
            "id": DEVICE_ID,
            "ts": ts,
            "soil": round(state["soil"], 1),
            "soil_raw": soil_raw,
            "temp": temp,
            "hum": hum,
            "light": light,
            "tank": round(state["tank"], 1),
            "pump": state["pump"],
            "mode": state["mode"],
            "buffered": False,
        }
        client.publish(TOPIC_TEL, json.dumps(payload), qos=0)
        print(payload)
        time.sleep(3)
except KeyboardInterrupt:
    client.publish(TOPIC_STATUS, "offline", qos=1, retain=True)
    client.loop_stop()
    client.disconnect()
