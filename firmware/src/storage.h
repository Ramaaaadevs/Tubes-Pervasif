#pragma once

#include <Arduino.h>
#include "rules.h"
#include "sensors.h"

void storageInit();
void storageLoadSettings(RuleSettings& rulesCfg, CalibrationConfig& calCfg);
void storageSaveRules(const RuleSettings& rulesCfg);
void storageSaveCalibration(const CalibrationConfig& calCfg);

// Ring buffer JSONL di LittleFS untuk data telemetri saat offline
bool storageBufferPush(const String& jsonLine);
size_t storageBufferCount();
// Baca hingga maxLines baris tertua; hapus baris yang berhasil terkirim melalui callback
size_t storageBufferFlush(bool (*publishFn)(const String& line), size_t maxLines = 10);
void storageBufferClear();
