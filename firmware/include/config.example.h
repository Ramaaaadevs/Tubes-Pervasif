#pragma once

// Salin file ini menjadi config.h lalu isi kredensial sebenarnya (jangan commit config.h!)
#define WIFI_SSID        "ssid"
#define WIFI_PASS        "password"

#define MQTT_HOST        "cluster-anda.s1.eu.hivemq.cloud"
#define MQTT_PORT        8883
#define MQTT_USER        "plantuser"
#define MQTT_PASS        "password"

#define PLANT_ID         "plant01"

// Set true jika modul relay 5V aktif pada LOW (umumnya Songle 1ch Active-LOW)
#define RELAY_ACTIVE_LOW true

// NTP untuk timestamp Unix & deteksi jam siang terik (WIB = UTC+7)
#define NTP_SERVER       "pool.ntp.org"
#define TZ_OFFSET_SEC    (7 * 3600)

// Jika true, ESP32 hanya jalan mode lokal (tanpa WiFi/MQTT) saat uji hardware
#define OFFLINE_ONLY_MODE false
