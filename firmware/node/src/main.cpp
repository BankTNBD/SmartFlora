// Sensor node: real soil moisture sensor + mocked DS18B20/DHT22/BH1750.
// Publishes to the gateway's Mosquitto as defined in contracts/node-gateway:
//   smartflora/v1/{node_id}/telemetry  QoS 1, not retained, every CYCLE_MS
//   smartflora/v1/{node_id}/status     QoS 1, retained: "online" on connect, "offline" as the Last Will
// Each telemetry line is also printed to serial.
#include <Arduino.h>
#ifdef ESP8266
#include <EEPROM.h>
#include <ESP8266WiFi.h>
#else
#include <Preferences.h>
#include <WiFi.h>
#endif
#include <espMqttClient.h>

#include "mock_sensors.h"
#include "secrets.h"  // copy secrets.example.h

#ifdef ESP8266
constexpr uint8_t PIN_SOIL = A0;  // Wemos D1 R1: only ADC, 10-bit, 0-3.3 V on the header
constexpr int ADC_MAX = 1023;
#else
constexpr uint8_t PIN_SOIL = 34;  // ESP32 ADC1 only: ADC2 is unusable while Wi-Fi is on
constexpr int ADC_MAX = 4095;
#endif
// Placeholder calibration: replace with the raw values read in dry air and in water.
constexpr int SOIL_DRY_RAW = ADC_MAX * 3 / 4;
constexpr int SOIL_WET_RAW = ADC_MAX / 4;
constexpr uint32_t CYCLE_MS = 5000;
constexpr uint32_t RECONNECT_MS = 5000;
constexpr char FW_VERSION[] = "0.1.0";

// espMqttClient keeps pointers to the client id, topic and Last Will payload, so these must outlive it.
char nodeId[18];  // "node-" + 12 hex digits
char topicTelemetry[48];
char topicStatus[48];
char willPayload[64];

espMqttClient mqtt;
uint32_t boot = 0;
uint32_t seq = 0;
uint32_t lastSampleMs = 0;
uint32_t lastConnectMs = 0;

// Boot counter: with seq it is the gateway's de-duplication key, so it must grow on every reset.
uint32_t nextBootCount() {
#ifdef ESP8266
  EEPROM.begin(4);
  uint32_t n;
  EEPROM.get(0, n);
  if (n == 0xFFFFFFFF) n = 0;  // blank flash
  n++;
  EEPROM.put(0, n);
  EEPROM.commit();
  return n;
#else
  Preferences prefs;
  prefs.begin("smartflora", false);
  uint32_t n = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", n);
  prefs.end();
  return n;
#endif
}

const char* resetReason() {
#ifdef ESP8266
  switch (ESP.getResetInfoPtr()->reason) {
    case REASON_DEFAULT_RST: return "power_on";
    case REASON_SOFT_RESTART: return "software";
    case REASON_WDT_RST:
    case REASON_SOFT_WDT_RST: return "watchdog";
    case REASON_DEEP_SLEEP_AWAKE: return "deep_sleep";
    default: return "other";
  }
#else
  switch (esp_reset_reason()) {
    case ESP_RST_POWERON: return "power_on";
    case ESP_RST_SW: return "software";
    case ESP_RST_INT_WDT:
    case ESP_RST_TASK_WDT:
    case ESP_RST_WDT: return "watchdog";
    case ESP_RST_BROWNOUT: return "brownout";
    case ESP_RST_DEEPSLEEP: return "deep_sleep";
    default: return "other";
  }
#endif
}

void publishOnline() {
  char json[320];
  // The soil sensor is real; the other three are mocked, so they are reported as absent.
  snprintf(json, sizeof(json),
           "{\"node_id\":\"%s\",\"state\":\"online\",\"fw_version\":\"%s\",\"uptime_s\":%lu,\"rssi_dbm\":%d,"
           "\"free_heap_bytes\":%lu,\"reset_reason\":\"%s\","
           "\"sensors\":{\"ds18b20\":\"absent\",\"soil\":\"ok\",\"dht22\":\"absent\",\"bh1750\":\"absent\"}}",
           nodeId, FW_VERSION, (unsigned long)(millis() / 1000), (int)WiFi.RSSI(), (unsigned long)ESP.getFreeHeap(),
           resetReason());
  mqtt.publish(topicStatus, 1, true, json);
}

void publishTelemetry() {
  int soilRaw = analogRead(PIN_SOIL);
  int soilPct = constrain(map(soilRaw, SOIL_DRY_RAW, SOIL_WET_RAW, 0, 100), 0, 100);

  char json[320];
  snprintf(json, sizeof(json),
           "{\"node_id\":\"%s\",\"boot\":%lu,\"seq\":%lu,\"uptime_s\":%lu,\"readings\":{"
           "\"soil_moisture_pct\":%d,\"soil_moisture_raw\":%d,\"soil_temp_c\":%.1f,"
           "\"air_temp_c\":%.1f,\"air_humidity_pct\":%.1f,\"light_lux\":%.0f},\"faults\":[]}",
           nodeId, (unsigned long)boot, (unsigned long)seq++, (unsigned long)(millis() / 1000), soilPct, soilRaw,
           mock::soilTempC(), mock::airTempC(), mock::airHumidityPct(), mock::lightLux());
  Serial.println(json);
  if (mqtt.connected()) mqtt.publish(topicTelemetry, 1, false, json);
}

void setup() {
  Serial.begin(115200);
#ifndef ESP8266
  analogReadResolution(12);
#endif
  boot = nextBootCount();

  WiFi.mode(WIFI_STA);
  uint8_t mac[6];
  WiFi.macAddress(mac);
  snprintf(nodeId, sizeof(nodeId), "node-%02x%02x%02x%02x%02x%02x", mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]);
  snprintf(topicTelemetry, sizeof(topicTelemetry), "smartflora/v1/%s/telemetry", nodeId);
  snprintf(topicStatus, sizeof(topicStatus), "smartflora/v1/%s/status", nodeId);
  snprintf(willPayload, sizeof(willPayload), "{\"node_id\":\"%s\",\"state\":\"offline\"}", nodeId);

  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setClientId(nodeId);
  mqtt.setCredentials(MQTT_USER, MQTT_PASSWORD);
  mqtt.setWill(topicStatus, 1, true, willPayload);
  mqtt.onConnect([](bool) { publishOnline(); });

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);  // the core reconnects on its own after a drop
  lastSampleMs = millis() - CYCLE_MS;       // first sample right away
  lastConnectMs = millis() - RECONNECT_MS;  // first connect attempt right away
}

void loop() {
  mqtt.loop();
  uint32_t now = millis();

  if (WiFi.status() == WL_CONNECTED && mqtt.disconnected() && now - lastConnectMs >= RECONNECT_MS) {
    lastConnectMs = now;
    mqtt.connect();
  }
  if (now - lastSampleMs >= CYCLE_MS) {
    lastSampleMs = now;
    publishTelemetry();
  }
}
