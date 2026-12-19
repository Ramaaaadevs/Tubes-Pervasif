#pragma once

#include <Arduino.h>

// Pemetaan pin fisik sesuai rangkaian SmartPlantCare
constexpr int PIN_SOIL_ADC = 34;  // Capacitive Soil Moisture v2.0 (ADC1)
constexpr int PIN_LDR_ADC  = 35;  // Modul LDR 4-pin AO (ADC1)
constexpr int PIN_DHT      = 4;   // DHT22 DATA
constexpr int PIN_HC_TRIG  = 5;   // HC-SR04 TRIG
constexpr int PIN_HC_ECHO  = 18;  // HC-SR04 ECHO (via pembagi tegangan 3x 1k)
constexpr int PIN_RELAY    = 26;  // Modul Relay 5V IN
constexpr int PIN_LED      = 27;  // LED Indikator Kuning (via resistor)

struct SensorSnapshot {
    int   soilRaw;
    float soilPct;
    bool  soilValid;

    int   ldrRaw;
    float lightPct;
    float lightLux;
    bool  ldrValid;

    float tempC;
    float humPct;
    bool  dhtValid;

    float tankDistCm;
    float tankPct;
    bool  tankValid;
};

struct CalibrationConfig {
    int   soilDryRaw   = 3200; // Nilai ADC udara kering (0%) - sesuaikan hasil kalibrasi
    int   soilWetRaw   = 1300; // Nilai ADC air/basah (100%) - sesuaikan hasil kalibrasi
    int   ldrDarkRaw   = 3800; // Nilai ADC saat LDR gelap
    int   ldrBrightRaw = 400;  // Nilai ADC saat LDR sangat terang
    float tankEmptyCm  = 20.0; // Jarak HC-SR04 ke dasar tandon kosong (cm)
    float tankFullCm   = 4.0;  // Jarak HC-SR04 ke permukaan air penuh (cm)
};

void sensorsInit();
SensorSnapshot sensorsReadAll(const CalibrationConfig& cal);
int readAdcAveraged(int pin, int samples = 10);
float readUltrasonicCm();
