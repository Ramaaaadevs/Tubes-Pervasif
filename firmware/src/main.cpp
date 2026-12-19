#include <Arduino.h>
#include <ArduinoJson.h>
#include <time.h>

#include "mqtt_client.h"
#include "rules.h"
#include "sensors.h"
#include "storage.h"

#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

#ifndef RELAY_ACTIVE_LOW
#define RELAY_ACTIVE_LOW true
#endif
#ifndef SIMULATE_SOIL_DHT
#define SIMULATE_SOIL_DHT true
#endif

namespace {
CalibrationConfig g_cal;
RuleSettings g_rules;
RuleEngine g_engine;
SensorSnapshot g_lastSnap{};

bool g_pumpOn = false;
bool g_ledManualOn = false;
unsigned long g_pumpStartedMs = 0;
unsigned long g_pumpTargetMs = 0;
unsigned long g_lastWaterFinishedMs = 0;
float g_soilBeforeWater = 0.0f;
String g_waterTrigger = "auto";
unsigned long g_lastReadMs = 0;
unsigned long g_lastFlushMs = 0;
unsigned long g_lastAlertPubMs = 0;
RuleDecisionKind g_lastAlertKind = RuleDecisionKind::NONE;

void setRelayHardware(bool turnOn) {
    // Relay PNP 5V + GPIO 3.3V: HIGH tidak cukup mematikan relay.
    // ON = OUTPUT LOW; OFF = INPUT (pin mengambang / open-drain).
    if (turnOn) {
        pinMode(PIN_RELAY, OUTPUT);
        digitalWrite(PIN_RELAY, LOW);
    } else {
        pinMode(PIN_RELAY, INPUT);
    }
}

long currentUnixTs() {
    time_t now = time(nullptr);
    return (now > 1600000000L) ? static_cast<long>(now) : 0L;
}

String buildTelemetryJson(const SensorSnapshot& s, bool buffered) {
    JsonDocument doc;
    doc["id"] = PLANT_ID;
    long ts = currentUnixTs();
    if (ts > 0) doc["ts"] = ts;
    if (s.soilValid) doc["soil"] = serialized(String(s.soilPct, 1));
    doc["soil_raw"] = s.soilRaw;
    if (s.dhtValid) {
        doc["temp"] = serialized(String(s.tempC, 1));
        doc["hum"]  = serialized(String(s.humPct, 1));
    }
    if (s.ldrValid) doc["light"] = roundf(s.lightLux);
    if (s.tankValid) doc["tank"] = serialized(String(s.tankPct, 1));
    doc["pump"] = g_pumpOn;
    doc["mode"] = g_rules.autoMode ? "auto" : "manual";
    doc["buffered"] = buffered;

    String out;
    serializeJson(doc, out);
    return out;
}

void publishEvent(const char* type, const char* msg, int duration = 0, const char* trigger = "", float soilBefore = 0.0f, float soilAfter = 0.0f) {
    JsonDocument doc;
    doc["type"] = type;
    long ts = currentUnixTs();
    if (ts > 0) doc["ts"] = ts;
    doc["message"] = msg;
    if (strcmp(type, "watering") == 0) {
        doc["trigger"] = trigger;
        doc["duration"] = duration;
        doc["soil_before"] = serialized(String(soilBefore, 1));
        doc["soil_after"]  = serialized(String(soilAfter, 1));
    } else if (strcmp(type, "tank_empty") == 0 && g_lastSnap.tankValid) {
        doc["tank"] = serialized(String(g_lastSnap.tankPct, 1));
    } else if (strcmp(type, "deferred_heat") == 0) {
        doc["soil"]  = serialized(String(g_lastSnap.soilPct, 1));
        doc["temp"]  = serialized(String(g_lastSnap.tempC, 1));
        doc["light"] = roundf(g_lastSnap.lightLux);
    }
    String out;
    serializeJson(doc, out);
    mqttPublishEvent(out);
}

void startPump(int durationSec, const char* trigger) {
    if (g_pumpOn) return;
    if (g_lastSnap.tankValid && g_lastSnap.tankPct < g_rules.tankMin) {
        Serial.println("[PUMP] Ditolak: tandon hampir kosong!");
        publishEvent("tank_empty", "Tandon kosong, pompa dikunci.");
        return;
    }
    int clamped = constrain(durationSec, 1, g_rules.maxWaterSec);
    g_pumpOn = true;
    g_pumpStartedMs = millis();
    g_pumpTargetMs = static_cast<unsigned long>(clamped) * 1000UL;
    g_soilBeforeWater = g_lastSnap.soilPct;
    g_waterTrigger = trigger;
    setRelayHardware(true);
    Serial.printf("[PUMP] ON (%s, %d detik)\n", trigger, clamped);
}

void stopPump(const char* reason) {
    if (!g_pumpOn) return;
    int dur = static_cast<int>((millis() - g_pumpStartedMs) / 1000UL);
    g_pumpOn = false;
    g_lastWaterFinishedMs = millis();
    setRelayHardware(false);
    Serial.printf("[PUMP] OFF (%s, aktual %d dtk)\n", reason, dur);
    publishEvent("watering", reason, dur, g_waterTrigger.c_str(), g_soilBeforeWater, g_lastSnap.soilPct);
}

bool publishBufferedLine(const String& line) {
    JsonDocument doc;
    if (deserializeJson(doc, line)) return true;  // buang baris rusak
    doc["buffered"] = true;
    String out;
    serializeJson(doc, out);
    return mqttPublishTelemetry(out);
}

void onCmdWater(int dur, const char* src) {
    startPump(dur, src);
}

void onCmdMode(bool autoMode) {
    g_rules.autoMode = autoMode;
    storageSaveRules(g_rules);
    Serial.printf("[MODE] Diubah ke %s\n", autoMode ? "AUTO" : "MANUAL");
}

void onCmdSet(float lo, float cr, float tg) {
    g_rules.soilLow = lo;
    g_rules.soilCritical = cr;
    g_rules.soilTarget = tg;
    storageSaveRules(g_rules);
    Serial.printf("[SET] low=%.1f crit=%.1f target=%.1f\n", lo, cr, tg);
}

void printHelp() {
    Serial.println();
    Serial.println("=== PERINTAH SMARTPLANTCARE (115200 baud) ===");
    Serial.println("  status       -> Tampilkan status WiFi/MQTT/Buffer/Aturan");
    Serial.println("  low / high   -> Uji level mentah GPIO26 (LOW auto-balik 3 dtk)");
    Serial.println("  water <dtk>  -> Nyalakan pompa lewat rule pengaman (1-30 dtk)");
    Serial.println("  l            -> Toggle LED Indikator (GPIO27)");
    Serial.println("  c            -> Kalibrasi cepat Soil, LDR, & HC-SR04 (10 dtk)");
    Serial.println("  flush        -> Paksa kirim buffer offline sekarang");
    Serial.println("  h            -> Tampilkan daftar perintah ini");
    Serial.println("=============================================");
}

void runQuickCalibration() {
    Serial.println("\n[KALIBRASI CEPAT 10 DETIK] Celup/angkat Soil & tutup/sinari LDR...");
    for (int i = 0; i < 20; ++i) {
        int soilRaw = readAdcAveraged(PIN_SOIL_ADC, 8);
        int ldrRaw = readAdcAveraged(PIN_LDR_ADC, 8);
        float distCm = readUltrasonicCm();
        Serial.printf("  #%02d | Soil_ADC=%4d | LDR_ADC=%4d | HC-SR04=%.1f cm\n",
                      i + 1, soilRaw, ldrRaw, distCm);
        delay(500);
    }
    Serial.println("[KALIBRASI SELESAI]\n");
}

void handleSerialCommand() {
    if (!Serial.available()) return;
    String cmd = Serial.readStringUntil('\n');
    cmd.trim();
    cmd.toLowerCase();

    if (cmd == "low") {
        pinMode(PIN_RELAY, OUTPUT);
        digitalWrite(PIN_RELAY, LOW);
        Serial.println("[RELAY] GPIO26 -> LOW (uji 3 dtk)");
        delay(3000);
        setRelayHardware(g_pumpOn);
        Serial.println("[RELAY] Kembali ke status normal");
    } else if (cmd == "high") {
        pinMode(PIN_RELAY, INPUT);
        Serial.println("[RELAY] GPIO26 -> floating (OFF)");
    } else if (cmd.startsWith("water ")) {
        int dur = cmd.substring(6).toInt();
        startPump(dur > 0 ? dur : 5, "manual");
    } else if (cmd == "l") {
        g_ledManualOn = !g_ledManualOn;
        digitalWrite(PIN_LED, g_ledManualOn ? HIGH : LOW);
        Serial.printf("[LED] GPIO27 -> %s\n", g_ledManualOn ? "ON" : "OFF");
    } else if (cmd == "c") {
        runQuickCalibration();
    } else if (cmd == "status") {
        Serial.printf("[STATUS] WiFi=%s MQTT=%s Mode=%s Pump=%s Buffer=%u low=%.0f crit=%.0f tgt=%.0f\n",
                      wifiIsConnected() ? "OK" : "OFF",
                      mqttIsConnected() ? "OK" : "OFF",
                      g_rules.autoMode ? "AUTO" : "MANUAL",
                      g_pumpOn ? "ON" : "OFF",
                      static_cast<unsigned>(storageBufferCount()),
                      g_rules.soilLow, g_rules.soilCritical, g_rules.soilTarget);
    } else if (cmd == "flush") {
        size_t n = storageBufferFlush(publishBufferedLine, 20);
        Serial.printf("[BUFFER] Terkirim ulang %u data\n", static_cast<unsigned>(n));
    } else if (cmd == "h" || cmd == "?") {
        printHelp();
    } else if (cmd.length() > 0) {
        Serial.printf("Perintah tidak dikenal: '%s' (ketik 'h')\n", cmd.c_str());
    }
}
}  // namespace

void setup() {
    Serial.begin(115200);
    delay(400);

    setRelayHardware(false);
    pinMode(PIN_LED, OUTPUT);
    digitalWrite(PIN_LED, LOW);

    storageInit();
    storageLoadSettings(g_rules, g_cal);
    sensorsInit();

    MqttCallbacks cbs{onCmdWater, onCmdMode, onCmdSet};
    mqttInit(cbs);

    Serial.println("\n========================================");
    Serial.println(" SmartPlantCare - Firmware Penuh ESP32");
    Serial.println("========================================");
    printHelp();
}

void loop() {
    handleSerialCommand();
    mqttLoop();

    unsigned long now = millis();

    // Flush buffer offline bertahap setiap 5 detik saat MQTT terhubung
    if (mqttIsConnected() && storageBufferCount() > 0 && (now - g_lastFlushMs >= 5000UL)) {
        g_lastFlushMs = now;
        size_t n = storageBufferFlush(publishBufferedLine, 5);
        if (n > 0) {
            Serial.printf("[BUFFER] Sinkronisasi %u data tertahan\n", static_cast<unsigned>(n));
        }
    }

    // Siklus pembacaan sensor + rule engine setiap 3 detik
    if (now - g_lastReadMs >= 3000UL) {
        g_lastReadMs = now;

        if (!g_ledManualOn) {
            digitalWrite(PIN_LED, HIGH);
            delay(40);
            digitalWrite(PIN_LED, LOW);
        }

        g_lastSnap = sensorsReadAll(g_cal);
#if SIMULATE_SOIL_DHT
        // Soil v2.0 & DHT22 fisik rusak/dilepas -> simulasi realistis (LDR & HC-SR04 tetap fisik asli)
        static float s_simSoilPct = 42.0f;
        if (g_pumpOn) {
            s_simSoilPct = min(75.0f, s_simSoilPct + 3.0f);
        } else if (s_simSoilPct > 42.0f) {
            s_simSoilPct = max(42.0f, s_simSoilPct - 0.5f);
        }
        g_lastSnap.soilPct = s_simSoilPct;
        g_lastSnap.soilRaw = static_cast<int>(roundf(
            g_cal.soilDryRaw + (s_simSoilPct / 100.0f) * (g_cal.soilWetRaw - g_cal.soilDryRaw)));
        g_lastSnap.soilValid = true;
        if (!g_lastSnap.dhtValid) {
            float wave = sinf(now / 60000.0f) * 0.4f;
            float lightRatio = g_lastSnap.ldrValid ? (g_lastSnap.lightPct / 100.0f) : 0.3f;
            g_lastSnap.tempC = 28.4f + lightRatio * 1.8f + wave;
            g_lastSnap.humPct = 64.0f - lightRatio * 4.0f - wave;
            g_lastSnap.dhtValid = true;
        }
#endif
        RuleDecision dec = g_engine.evaluate(
            g_lastSnap, g_rules, g_pumpOn,
            g_pumpStartedMs, g_pumpTargetMs,
            g_lastWaterFinishedMs, now,
            g_waterTrigger != "manual"
        );

        if (dec.kind == RuleDecisionKind::START_WATER) {
            startPump(dec.durationSec, dec.trigger);
        } else if (dec.kind == RuleDecisionKind::STOP_WATER) {
            stopPump(dec.message);
        } else if (dec.kind != RuleDecisionKind::NONE &&
                   (dec.kind != g_lastAlertKind || (now - g_lastAlertPubMs > 300000UL))) {
            g_lastAlertKind = dec.kind;
            g_lastAlertPubMs = now;
            if (dec.kind == RuleDecisionKind::TANK_EMPTY) publishEvent("tank_empty", dec.message);
            else if (dec.kind == RuleDecisionKind::SENSOR_ERROR) publishEvent("sensor_error", dec.message);
            else if (dec.kind == RuleDecisionKind::DEFERRED_HEAT) publishEvent("deferred_heat", dec.message);
        }

        // Kirim telemetri ke MQTT, atau simpan ke buffer offline LittleFS
        String json = buildTelemetryJson(g_lastSnap, false);
        if (!mqttPublishTelemetry(json)) {
            storageBufferPush(json);
        }

        Serial.printf("--- Sensor [%s | buf=%u] ---\n",
                      g_engine.statusText(), static_cast<unsigned>(storageBufferCount()));
        Serial.printf("  Soil v2.0 (GPIO34) : raw=%4d | %.1f%% | %s\n",
                      g_lastSnap.soilRaw, g_lastSnap.soilPct, g_lastSnap.soilValid ? "OK" : "CEK");
        Serial.printf("  LDR AO    (GPIO35) : raw=%4d | %.0f lux | %s\n",
                      g_lastSnap.ldrRaw, g_lastSnap.lightLux, g_lastSnap.ldrValid ? "OK" : "ERR");
        if (g_lastSnap.dhtValid) {
            Serial.printf("  DHT22     (GPIO4)  : %.1f C | %.1f%% | OK\n", g_lastSnap.tempC, g_lastSnap.humPct);
        } else {
            Serial.println("  DHT22     (GPIO4)  : GAGAL BACA");
        }
        if (g_lastSnap.tankValid) {
            Serial.printf("  HC-SR04   (5/18)   : %.1f cm | %.1f%% | OK\n", g_lastSnap.tankDistCm, g_lastSnap.tankPct);
        } else {
            Serial.println("  HC-SR04   (5/18)   : TIMEOUT");
        }
    }
}
