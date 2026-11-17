// Mock-data sketch: every sensor is simulated (see mock_sensors.h), no sensor needs to be wired.
// Prints one telemetry-shaped JSON line (contracts/node-gateway/node-telemetry.schema.json) per cycle.
#include <Arduino.h>
#ifdef ESP8266
#include <ESP8266WiFi.h>
#else
#include <WiFi.h>
#endif

#include "mock_sensors.h"

constexpr int ADC_MAX = 4095;  // 12-bit, as in the contract
// Placeholder calibration: replace with the raw values read in dry air and in water.
constexpr int SOIL_DRY_RAW = ADC_MAX * 3 / 4;
constexpr int SOIL_WET_RAW = ADC_MAX / 4;
constexpr uint32_t CYCLE_MS = 5000;

char nodeId[18];  // "node-" + 12 hex digits
uint32_t seq = 0;

void setup() {
  Serial.begin(115200);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(nodeId, sizeof(nodeId), "node-%02x%02x%02x%02x%02x%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
}

void loop() {
  int soilRaw = mock::soilMoistureRaw();
  int soilPct = constrain(map(soilRaw, SOIL_DRY_RAW, SOIL_WET_RAW, 0, 100), 0, 100);

  Serial.printf(
      "{\"node_id\":\"%s\",\"boot\":0,\"seq\":%lu,\"uptime_s\":%lu,\"readings\":{"
      "\"soil_moisture_pct\":%d,\"soil_moisture_raw\":%d,\"soil_temp_c\":%.1f,"
      "\"air_temp_c\":%.1f,\"air_humidity_pct\":%.1f,\"light_lux\":%.0f},\"faults\":[]}\n",
      nodeId, (unsigned long)seq++, (unsigned long)(millis() / 1000), soilPct, soilRaw, mock::soilTempC(),
      mock::airTempC(), mock::airHumidityPct(), mock::lightLux());
  delay(CYCLE_MS);
}
