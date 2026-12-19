#include "rules.h"

RuleDecision RuleEngine::evaluate(const SensorSnapshot& s,
                                  const RuleSettings& cfg,
                                  bool pumpOn,
                                  unsigned long pumpStartedMs,
                                  unsigned long pumpTargetDurationMs,
                                  unsigned long lastWaterFinishedMs,
                                  unsigned long nowMs,
                                  bool checkSoilTarget) {
    RuleDecision d{};

    // 1. Pengaman tandon kosong (prioritas tertinggi)
    if (s.tankValid && s.tankPct < cfg.tankMin) {
        status_ = "tank_empty";
        if (pumpOn) {
            d.kind = RuleDecisionKind::STOP_WATER;
            d.message = "Tandon hampir kosong, pompa dihentikan.";
        } else {
            d.kind = RuleDecisionKind::TANK_EMPTY;
            d.message = "Tandon hampir kosong, pompa dikunci.";
        }
        return d;
    }

    // 2. Pengaman sensor tanah tidak valid
    if (!s.soilValid) {
        status_ = "sensor_error";
        if (pumpOn) {
            d.kind = RuleDecisionKind::STOP_WATER;
            d.message = "Sensor tanah error saat menyiram, pompa dihentikan.";
        } else {
            d.kind = RuleDecisionKind::SENSOR_ERROR;
            d.message = "Sensor tanah tidak valid (cek kabel/kalibrasi).";
        }
        return d;
    }

    // 3. Jika pompa sedang menyala: cek durasi target, batas maksimal, atau hysteresis soil_target
    if (pumpOn) {
        status_ = "watering";
        unsigned long elapsed = nowMs - pumpStartedMs;
        unsigned long maxMs = static_cast<unsigned long>(cfg.maxWaterSec) * 1000UL;
        if (elapsed >= pumpTargetDurationMs || elapsed >= maxMs || (checkSoilTarget && s.soilPct >= cfg.soilTarget)) {
            d.kind = RuleDecisionKind::STOP_WATER;
            d.message = "Penyiraman selesai.";
        }
        return d;
    }

    // 4. Mode manual: tidak melakukan penyiraman otomatis
    if (!cfg.autoMode) {
        status_ = "ok";
        return d;
    }

    // 5. Cooldown antar penyiraman otomatis
    unsigned long cooldownMs = static_cast<unsigned long>(cfg.cooldownSec) * 1000UL;
    if (lastWaterFinishedMs != 0 && (nowMs - lastWaterFinishedMs) < cooldownMs) {
        status_ = "ok";
        return d;
    }

    // 6. Kritis: langsung siram darurat meski siang terik
    if (s.soilPct < cfg.soilCritical) {
        status_ = "watering";
        d.kind = RuleDecisionKind::START_WATER;
        d.durationSec = cfg.emergWaterSec;
        d.trigger = "emergency";
        d.message = "Tanah sangat kering, siram darurat.";
        return d;
    }

    // 7. Kering normal: cek konteks panas & cahaya terik
    if (s.soilPct < cfg.soilLow) {
        bool hotAndBright = s.dhtValid && s.ldrValid &&
                            (s.tempC > cfg.heatTempC) &&
                            (s.lightLux > cfg.heatLightLux);
        if (hotAndBright) {
            status_ = "deferred_heat";
            d.kind = RuleDecisionKind::DEFERRED_HEAT;
            d.message = "Tanah kering tapi siang terik, siram ditunda.";
            return d;
        }
        status_ = "watering";
        d.kind = RuleDecisionKind::START_WATER;
        d.durationSec = cfg.autoWaterSec;
        d.trigger = "auto";
        d.message = "Tanah mulai kering, siram otomatis.";
        return d;
    }

    status_ = "ok";
    return d;
}
