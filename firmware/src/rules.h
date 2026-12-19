#pragma once

#include <Arduino.h>
#include "sensors.h"

struct RuleSettings {
    float soilLow      = 35.0f;
    float soilCritical = 20.0f;
    float soilTarget   = 60.0f;
    float tankMin      = 15.0f;
    bool  autoMode     = true;
    int   cooldownSec  = 90;
    int   maxWaterSec  = 30;
    int   autoWaterSec = 6;
    int   emergWaterSec = 8;
    float heatTempC    = 32.0f;
    float heatLightLux = 30000.0f;
};

enum class RuleDecisionKind {
    NONE,
    START_WATER,
    STOP_WATER,
    DEFERRED_HEAT,
    TANK_EMPTY,
    SENSOR_ERROR
};

struct RuleDecision {
    RuleDecisionKind kind = RuleDecisionKind::NONE;
    int durationSec = 0;
    const char* trigger = "auto";
    const char* message = "";
};

class RuleEngine {
public:
    RuleDecision evaluate(const SensorSnapshot& s,
                          const RuleSettings& cfg,
                          bool pumpOn,
                          unsigned long pumpStartedMs,
                          unsigned long pumpTargetDurationMs,
                          unsigned long lastWaterFinishedMs,
                          unsigned long nowMs,
                          bool checkSoilTarget = true);
    const char* statusText() const { return status_; }

private:
    const char* status_ = "ok";
};
