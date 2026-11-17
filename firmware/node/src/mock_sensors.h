// Stand-ins for all sensors (soil moisture, DS18B20, DHT22, BH1750) while no hardware is attached.
// Slow sine drift so a dashboard looks alive. Replace each call in main.cpp with the real driver.
#pragma once
#include <Arduino.h>
#include <math.h>

namespace mock {

inline float wave(float mid, float amp, float periodS) {
  return mid + amp * sinf(2.0f * PI * (millis() / 1000.0f) / periodS);
}

inline int soilMoistureRaw() { return (int)wave(2000.0f, 600.0f, 240); }  // 12-bit, 1400..2600
inline float soilTempC() { return wave(24.5f, 2.0f, 600); }
inline float airTempC() { return wave(27.5f, 3.0f, 420); }
inline float airHumidityPct() { return wave(60.0f, 10.0f, 300); }
inline float lightLux() { return wave(15000.0f, 14000.0f, 900); }

}  // namespace mock
