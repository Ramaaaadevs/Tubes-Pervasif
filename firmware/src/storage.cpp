#include "storage.h"
#include <LittleFS.h>
#include <Preferences.h>

namespace {
Preferences prefs;
const char* BUFFER_PATH = "/buffer.jsonl";
const char* TEMP_PATH = "/buffer.tmp";
constexpr size_t MAX_BUFFER_LINES = 200;
bool fsReady = false;
}  // namespace

void storageInit() {
    if (LittleFS.begin(true)) {
        fsReady = true;
    } else {
        Serial.println("[STORAGE] Gagal mount LittleFS (buffer offline nonaktif)");
    }
}

void storageLoadSettings(RuleSettings& r, CalibrationConfig& c) {
    prefs.begin("spc", true);
    r.soilLow      = prefs.getFloat("soil_low", r.soilLow);
    r.soilCritical = prefs.getFloat("soil_crit", r.soilCritical);
    r.soilTarget   = prefs.getFloat("soil_tgt", r.soilTarget);
    r.tankMin      = prefs.getFloat("tank_min", r.tankMin);
    r.autoMode     = prefs.getBool("auto_mode", r.autoMode);

    c.soilDryRaw   = prefs.getInt("soil_dry", c.soilDryRaw);
    c.soilWetRaw   = prefs.getInt("soil_wet", c.soilWetRaw);
    c.ldrDarkRaw   = prefs.getInt("ldr_dark", c.ldrDarkRaw);
    c.ldrBrightRaw = prefs.getInt("ldr_brt", c.ldrBrightRaw);
    c.tankEmptyCm  = prefs.getFloat("tk_emp", c.tankEmptyCm);
    c.tankFullCm   = prefs.getFloat("tk_full", c.tankFullCm);
    prefs.end();
}

void storageSaveRules(const RuleSettings& r) {
    prefs.begin("spc", false);
    prefs.putFloat("soil_low", r.soilLow);
    prefs.putFloat("soil_crit", r.soilCritical);
    prefs.putFloat("soil_tgt", r.soilTarget);
    prefs.putFloat("tank_min", r.tankMin);
    prefs.putBool("auto_mode", r.autoMode);
    prefs.end();
}

void storageSaveCalibration(const CalibrationConfig& c) {
    prefs.begin("spc", false);
    prefs.putInt("soil_dry", c.soilDryRaw);
    prefs.putInt("soil_wet", c.soilWetRaw);
    prefs.putInt("ldr_dark", c.ldrDarkRaw);
    prefs.putInt("ldr_brt", c.ldrBrightRaw);
    prefs.putFloat("tk_emp", c.tankEmptyCm);
    prefs.putFloat("tk_full", c.tankFullCm);
    prefs.end();
}

size_t storageBufferCount() {
    if (!fsReady || !LittleFS.exists(BUFFER_PATH)) return 0;
    File f = LittleFS.open(BUFFER_PATH, "r");
    if (!f) return 0;
    size_t count = 0;
    while (f.available()) {
        if (f.read() == '\n') count++;
    }
    f.close();
    return count;
}

bool storageBufferPush(const String& jsonLine) {
    if (!fsReady) return false;
    if (storageBufferCount() >= MAX_BUFFER_LINES) {
        // Buang 10 baris tertua agar file tidak memenuhi flash
        File src = LittleFS.open(BUFFER_PATH, "r");
        File dst = LittleFS.open(TEMP_PATH, "w");
        if (src && dst) {
            size_t skipped = 0;
            while (src.available()) {
                String line = src.readStringUntil('\n');
                if (skipped < 10) {
                    skipped++;
                    continue;
                }
                line.trim();
                if (line.length() > 0) dst.println(line);
            }
            src.close();
            dst.close();
            LittleFS.remove(BUFFER_PATH);
            LittleFS.rename(TEMP_PATH, BUFFER_PATH);
        }
    }
    File f = LittleFS.open(BUFFER_PATH, "a");
    if (!f) return false;
    f.println(jsonLine);
    f.close();
    return true;
}

size_t storageBufferFlush(bool (*publishFn)(const String& line), size_t maxLines) {
    if (!fsReady || !LittleFS.exists(BUFFER_PATH) || !publishFn) return 0;

    File src = LittleFS.open(BUFFER_PATH, "r");
    if (!src) return 0;

    File dst = LittleFS.open(TEMP_PATH, "w");
    if (!dst) {
        src.close();
        return 0;
    }

    size_t sent = 0;
    bool keepRest = false;
    while (src.available()) {
        String line = src.readStringUntil('\n');
        line.trim();
        if (line.length() == 0) continue;

        if (!keepRest && sent < maxLines) {
            if (publishFn(line)) {
                sent++;
            } else {
                keepRest = true;
                dst.println(line);
            }
        } else {
            dst.println(line);
        }
    }
    src.close();
    dst.close();

    LittleFS.remove(BUFFER_PATH);
    if (sent == 0 && !keepRest) {
        LittleFS.remove(TEMP_PATH);
    } else {
        File check = LittleFS.open(TEMP_PATH, "r");
        bool hasData = check && check.size() > 0;
        if (check) check.close();
        if (hasData) {
            LittleFS.rename(TEMP_PATH, BUFFER_PATH);
        } else {
            LittleFS.remove(TEMP_PATH);
        }
    }
    return sent;
}

void storageBufferClear() {
    if (fsReady && LittleFS.exists(BUFFER_PATH)) {
        LittleFS.remove(BUFFER_PATH);
    }
}
