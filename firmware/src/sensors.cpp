#include "sensors.h"
#include <DHT.h>

namespace {
constexpr uint8_t DHT_TYPE_USED = DHT22;
DHT dht(PIN_DHT, DHT_TYPE_USED);

float mapClamp(float x, float inMin, float inMax, float outMin, float outMax) {
    if (inMax == inMin) return outMin;
    float t = (x - inMin) / (inMax - inMin);
    if (t < 0.0f) t = 0.0f;
    if (t > 1.0f) t = 1.0f;
    return outMin + t * (outMax - outMin);
}
}  // namespace

void sensorsInit() {
    analogReadResolution(12);
    analogSetPinAttenuation(PIN_SOIL_ADC, ADC_11db);
    analogSetPinAttenuation(PIN_LDR_ADC, ADC_11db);

    pinMode(PIN_HC_TRIG, OUTPUT);
    digitalWrite(PIN_HC_TRIG, LOW);
    pinMode(PIN_HC_ECHO, INPUT);

    dht.begin();
}

int readAdcAveraged(int pin, int samples) {
    long sum = 0;
    for (int i = 0; i < samples; ++i) {
        sum += analogRead(pin);
        delay(5);
    }
    return static_cast<int>(sum / samples);
}

float readUltrasonicCm() {
    float valid[3];
    int count = 0;

    for (int i = 0; i < 3; ++i) {
        digitalWrite(PIN_HC_TRIG, LOW);
        delayMicroseconds(3);
        digitalWrite(PIN_HC_TRIG, HIGH);
        delayMicroseconds(10);
        digitalWrite(PIN_HC_TRIG, LOW);

        unsigned long dur = pulseIn(PIN_HC_ECHO, HIGH, 30000UL);  // timeout 30 ms (~5 m)
        if (dur > 0) {
            float cm = (dur * 0.0343f) * 0.5f;
            if (cm >= 2.0f && cm <= 400.0f) {
                valid[count++] = cm;
            }
        }
        delay(25);
    }

    if (count == 0) return -1.0f;
    if (count == 1) return valid[0];
    if (count == 2) return 0.5f * (valid[0] + valid[1]);

    if (valid[0] > valid[1]) { float t = valid[0]; valid[0] = valid[1]; valid[1] = t; }
    if (valid[1] > valid[2]) { float t = valid[1]; valid[1] = valid[2]; valid[2] = t; }
    if (valid[0] > valid[1]) { float t = valid[0]; valid[0] = valid[1]; valid[1] = t; }
    return valid[1];
}

SensorSnapshot sensorsReadAll(const CalibrationConfig& cal) {
    SensorSnapshot s{};

    // 1. Soil Moisture Capacitive v2.0 (GPIO34)
    s.soilRaw = readAdcAveraged(PIN_SOIL_ADC, 12);
    s.soilValid = (s.soilRaw > 100 && s.soilRaw < 4050);
    s.soilPct = mapClamp(static_cast<float>(s.soilRaw),
                         static_cast<float>(cal.soilDryRaw),
                         static_cast<float>(cal.soilWetRaw),
                         0.0f, 100.0f);

    // 2. Modul LDR 4-pin AO (GPIO35) -> estimasi persen & lux (0..40000 lux)
    s.ldrRaw = readAdcAveraged(PIN_LDR_ADC, 10);
    s.ldrValid = (s.ldrRaw >= 0 && s.ldrRaw <= 4095);
    s.lightPct = mapClamp(static_cast<float>(s.ldrRaw),
                          static_cast<float>(cal.ldrDarkRaw),
                          static_cast<float>(cal.ldrBrightRaw),
                          0.0f, 100.0f);
    s.lightLux = (s.lightPct / 100.0f) * 40000.0f;

    // 3. DHT22 (GPIO4) — tolak 0.0/0.0 yang biasanya muncul jika polaritas terbalik/DATA LOW
    s.humPct = dht.readHumidity();
    s.tempC = dht.readTemperature();
    bool notAllZero = !(s.tempC == 0.0f && s.humPct == 0.0f);
    s.dhtValid = !isnan(s.humPct) && !isnan(s.tempC) && notAllZero &&
                 s.tempC > -10.0f && s.tempC < 60.0f &&
                 s.humPct >= 0.0f && s.humPct <= 100.0f;

    // 4. HC-SR04 (TRIG GPIO5, ECHO GPIO18)
    s.tankDistCm = readUltrasonicCm();
    s.tankValid = (s.tankDistCm > 0.0f);
    if (s.tankValid) {
        s.tankPct = mapClamp(s.tankDistCm, cal.tankEmptyCm, cal.tankFullCm, 0.0f, 100.0f);
    } else {
        s.tankPct = 0.0f;
    }

    return s;
}
