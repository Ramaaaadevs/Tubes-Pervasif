#include "mqtt_client.h"

#include <ArduinoJson.h>
#include <PubSubClient.h>
#include <WiFi.h>
#include <WiFiClientSecure.h>
#include <time.h>

#if __has_include("config.h")
#include "config.h"
#else
#include "config.example.h"
#endif

#ifndef OFFLINE_ONLY_MODE
#define OFFLINE_ONLY_MODE false
#endif
#ifndef NTP_SERVER
#define NTP_SERVER "pool.ntp.org"
#endif
#ifndef TZ_OFFSET_SEC
#define TZ_OFFSET_SEC (7 * 3600)
#endif

namespace {
WiFiClient plainClient;
WiFiClientSecure tlsClient;
PubSubClient mqtt(tlsClient);

MqttCallbacks g_cbs;
String g_topicTelemetry;
String g_topicStatus;
String g_topicEvent;
String g_topicCmd;

unsigned long g_lastWifiAttemptMs = 0;
unsigned long g_lastMqttAttemptMs = 0;
bool g_ntpStarted = false;

void onMqttMessage(char* topic, byte* payload, unsigned int length) {
    if (String(topic) != g_topicCmd) return;

    JsonDocument doc;
    DeserializationError err = deserializeJson(doc, payload, length);
    if (err) {
        Serial.printf("[MQTT] JSON cmd tidak valid: %s\n", err.c_str());
        return;
    }

    const char* cmd = doc["cmd"] | "";
    if (strcmp(cmd, "water") == 0) {
        int dur = doc["duration"] | 5;
        const char* src = doc["source"] | "remote";
        if (dur >= 1 && dur <= 30 && g_cbs.onWater) {
            g_cbs.onWater(dur, src);
        }
    } else if (strcmp(cmd, "mode") == 0) {
        const char* val = doc["value"] | "auto";
        if (g_cbs.onMode) {
            g_cbs.onMode(strcmp(val, "auto") == 0);
        }
    } else if (strcmp(cmd, "set") == 0) {
        float lo = doc["soil_low"] | 35.0f;
        float cr = doc["soil_critical"] | 20.0f;
        float tg = doc["soil_target"] | 60.0f;
        if (cr > 0 && cr < lo && lo < tg && tg <= 100 && g_cbs.onSet) {
            g_cbs.onSet(lo, cr, tg);
        }
    }
}

void ensureWifi() {
    if (OFFLINE_ONLY_MODE) return;
    if (WiFi.status() == WL_CONNECTED) {
        if (!g_ntpStarted) {
            configTime(TZ_OFFSET_SEC, 0, NTP_SERVER);
            g_ntpStarted = true;
        }
        return;
    }
    unsigned long now = millis();
    if (g_lastWifiAttemptMs != 0 && now - g_lastWifiAttemptMs < 15000UL) return;
    g_lastWifiAttemptMs = now;
    Serial.printf("[WIFI] Menyambung ke %s...\n", WIFI_SSID);
    WiFi.mode(WIFI_STA);
    WiFi.begin(WIFI_SSID, WIFI_PASS);
}

void ensureMqtt() {
    if (OFFLINE_ONLY_MODE || WiFi.status() != WL_CONNECTED || mqtt.connected()) return;
    unsigned long now = millis();
    if (g_lastMqttAttemptMs != 0 && now - g_lastMqttAttemptMs < 10000UL) return;
    g_lastMqttAttemptMs = now;

    String clientId = String("spc-") + PLANT_ID + "-" + String((uint32_t)ESP.getEfuseMac(), HEX);
    Serial.printf("[MQTT] Menghubungkan ke %s:%d...\n", MQTT_HOST, MQTT_PORT);

    bool ok = mqtt.connect(
        clientId.c_str(),
        MQTT_USER,
        MQTT_PASS,
        g_topicStatus.c_str(),
        1,
        true,
        "offline"
    );
    if (ok) {
        Serial.println("[MQTT] Terhubung!");
        mqtt.publish(g_topicStatus.c_str(), "online", true);
        mqtt.subscribe(g_topicCmd.c_str(), 1);
    } else {
        Serial.printf("[MQTT] Gagal rc=%d (retry nanti)\n", mqtt.state());
    }
}
}  // namespace

void mqttInit(const MqttCallbacks& cbs) {
    g_cbs = cbs;
    g_topicTelemetry = String("plant/") + PLANT_ID + "/telemetry";
    g_topicStatus    = String("plant/") + PLANT_ID + "/status";
    g_topicEvent     = String("plant/") + PLANT_ID + "/event";
    g_topicCmd       = String("plant/") + PLANT_ID + "/cmd";

    if (MQTT_PORT == 8883) {
        // Untuk demo cepat HiveMQ Cloud tanpa bundle CA cert; ganti dengan setCACert untuk produksi
        tlsClient.setInsecure();
        mqtt.setClient(tlsClient);
    } else {
        mqtt.setClient(plainClient);
    }
    mqtt.setServer(MQTT_HOST, MQTT_PORT);
    mqtt.setBufferSize(512);
    mqtt.setCallback(onMqttMessage);

    ensureWifi();
}

void mqttLoop() {
    if (OFFLINE_ONLY_MODE) return;
    ensureWifi();
    ensureMqtt();
    if (mqtt.connected()) {
        mqtt.loop();
    }
}

bool mqttIsConnected() {
    return !OFFLINE_ONLY_MODE && mqtt.connected();
}

bool wifiIsConnected() {
    return !OFFLINE_ONLY_MODE && WiFi.status() == WL_CONNECTED;
}

bool mqttPublishTelemetry(const String& jsonPayload) {
    if (!mqttIsConnected()) return false;
    return mqtt.publish(g_topicTelemetry.c_str(), jsonPayload.c_str(), false);
}

bool mqttPublishEvent(const String& jsonPayload) {
    if (!mqttIsConnected()) return false;
    return mqtt.publish(g_topicEvent.c_str(), jsonPayload.c_str(), false);
}
