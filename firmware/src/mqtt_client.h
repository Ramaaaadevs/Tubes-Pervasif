#pragma once

#include <Arduino.h>

using CmdWaterCallback = void (*)(int durationSec, const char* source);
using CmdModeCallback  = void (*)(bool autoMode);
using CmdSetCallback   = void (*)(float soilLow, float soilCritical, float soilTarget);

struct MqttCallbacks {
    CmdWaterCallback onWater = nullptr;
    CmdModeCallback  onMode  = nullptr;
    CmdSetCallback   onSet   = nullptr;
};

void mqttInit(const MqttCallbacks& cbs);
void mqttLoop();
bool mqttIsConnected();
bool wifiIsConnected();

bool mqttPublishTelemetry(const String& jsonPayload);
bool mqttPublishEvent(const String& jsonPayload);
