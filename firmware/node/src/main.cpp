// Sensor node (ESP32): real AM2301 (DHT21), DS18B20, BH1750 and soil moisture sensors.
// Publishes to the gateway's Mosquitto as defined in contracts/node-gateway:
//   smartflora/v1/{node_id}/telemetry  QoS 1, not retained, every CYCLE_MS
//   smartflora/v1/{node_id}/status     QoS 1, retained: "online" on connect, "offline" as the Last Will
// Each telemetry line is also printed to serial.
// The sensors are read on a task of their own (sampler.h); loop() handles OTA and MQTT and publishes the newest sample.
// New firmware can be pushed over Wi-Fi (ota.h).
// The task watchdog restarts the board if loop() or the sampler task hangs.
#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <espMqttClient.h>

#include "ota.h"
#include "sampler.h"
#include "secrets.h"  // copy secrets.example.h
#include "sensors.h"

constexpr uint32_t CYCLE_MS = 5000;
constexpr uint32_t WARMUP_MS = 2000;  // the DHT21 needs about 2 s after power-up before its first read
constexpr uint32_t RECONNECT_MS = 5000;
constexpr uint32_t WATCHDOG_S = 30;  // loop() or the sampler stalled for this long restarts the node
constexpr char FW_VERSION[] = "0.4.0";  // raise on every release: node status reports it

// espMqttClient keeps pointers to the client id, topic and Last Will payload, so these must outlive it.
char nodeId[18];  // "node-" + 12 hex digits
char topicTelemetry[48];
char topicStatus[48];
char willPayload[64];

// The client runs on a FreeRTOS task of its own, so loop() must not call mqtt.loop(): two tasks would then drive one
// connection. The task ranks above loop() (priority 1) on the same core, so loop() cannot call connect() between the
// task seeing "disconnected" and suspending itself, which would lose the wake-up.
espMqttClient mqtt(/*priority=*/2, /*core=*/1);
uint32_t boot = 0;
uint32_t publishedSeq = UINT32_MAX;  // no sample yet
uint32_t lastConnectMs = 0;

// Boot counter: with seq it is the gateway's de-duplication key, so it must grow on every reset.
uint32_t nextBootCount() {
  Preferences prefs;
  prefs.begin("smartflora", false);
  uint32_t n = prefs.getUInt("boot", 0) + 1;
  prefs.putUInt("boot", n);
  prefs.end();
  return n;
}

const char* resetReason() {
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
}

void publishOnline() {
  char json[360];
  // Sensor states come from the latest reads, so they reflect what is actually wired. This runs on the MQTT task.
  sampler::Sample s;
  const bool sampled = sampler::latest(s);
  auto statusOf = [&](sensors::Sensor sensor) { return sampled ? s.status[sensor] : "absent"; };
  snprintf(json, sizeof(json),
           "{\"node_id\":\"%s\",\"state\":\"online\",\"fw_version\":\"%s\",\"uptime_s\":%lu,\"rssi_dbm\":%d,"
           "\"free_heap_bytes\":%lu,\"reset_reason\":\"%s\","
           "\"sensors\":{\"ds18b20\":\"%s\",\"soil\":\"%s\",\"dht22\":\"%s\",\"bh1750\":\"%s\"}}",
           nodeId, FW_VERSION, (unsigned long)(millis() / 1000), (int)WiFi.RSSI(), (unsigned long)ESP.getFreeHeap(),
           resetReason(), statusOf(sensors::DS18B20), statusOf(sensors::SOIL), statusOf(sensors::DHT22),
           statusOf(sensors::BH1750_));
  mqtt.publish(topicStatus, 1, true, json);
}

// A failed sensor is sent as null, never 0 (contracts/README.md).
void number(char* out, size_t n, bool ok, const char* fmt, double v) {
  if (ok) snprintf(out, n, fmt, v);
  else snprintf(out, n, "null");
}

void publishTelemetry(const sampler::Sample& s) {
  const bool okSoil = !s.soilFault, okDs = !s.dsFault, okAir = !s.airFault, okLight = !s.lightFault;

  char vPct[8], vRaw[8], vSoilT[12], vAirT[12], vHum[12], vLux[12];
  number(vPct, sizeof(vPct), okSoil, "%.0f", s.soilPct);
  number(vRaw, sizeof(vRaw), okSoil, "%.0f", s.soilRaw);
  number(vSoilT, sizeof(vSoilT), okDs, "%.1f", s.soilTempC);
  number(vAirT, sizeof(vAirT), okAir, "%.1f", s.airTempC);
  number(vHum, sizeof(vHum), okAir, "%.1f", s.airHumidityPct);
  number(vLux, sizeof(vLux), okLight, "%.0f", s.lux);

  char faults[220];
  size_t len = 0;
  faults[0] = '\0';
  auto addFault = [&](bool ok, const char* sensor, const char* code) {
    if (ok) return;
    len += snprintf(faults + len, sizeof(faults) - len, "%s{\"sensor\":\"%s\",\"code\":\"%s\"}", len ? "," : "", sensor, code);
  };
  addFault(okSoil, "soil", s.soilFault);
  addFault(okDs, "ds18b20", s.dsFault);
  addFault(okAir, "dht22", s.airFault);
  addFault(okLight, "bh1750", s.lightFault);

  char json[512];
  snprintf(json, sizeof(json),
           "{\"node_id\":\"%s\",\"boot\":%lu,\"seq\":%lu,\"uptime_s\":%lu,\"readings\":{"
           "\"soil_moisture_pct\":%s,\"soil_moisture_raw\":%s,\"soil_temp_c\":%s,"
           "\"air_temp_c\":%s,\"air_humidity_pct\":%s,\"light_lux\":%s},\"faults\":[%s]}",
           nodeId, (unsigned long)boot, (unsigned long)s.seq, (unsigned long)(s.sampledMs / 1000), vPct, vRaw, vSoilT,
           vAirT, vHum, vLux, faults);
  Serial.println(json);
  if (mqtt.connected()) mqtt.publish(topicTelemetry, 1, false, json);
}

void setup() {
  Serial.begin(115200);
  analogReadResolution(12);
  boot = nextBootCount();
  sensors::begin();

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
  ota::begin(nodeId, sampler::pause, sampler::resume);

  WiFi.begin(WIFI_SSID, WIFI_PASSWORD);  // the core reconnects on its own after a drop
  lastConnectMs = millis() - RECONNECT_MS;  // no back-off before the first connect attempt

  // The new timeout also applies to the core 0 idle task, which the system already watches.
  esp_task_wdt_init(WATCHDOG_S, /*panic=*/true);  // panic: restart
  sampler::begin(CYCLE_MS, WARMUP_MS);
  enableLoopWDT();                                // the core feeds it before every loop()
}

void loop() {
  ota::handle();
  uint32_t now = millis();

  sampler::Sample s;
  const bool sampled = sampler::latest(s);
  // The first connect waits for the first sample: the retained node status takes the sensor states from it.
  if (sampled && WiFi.status() == WL_CONNECTED && mqtt.disconnected() && now - lastConnectMs >= RECONNECT_MS) {
    lastConnectMs = now;
    mqtt.connect();
  }
  if (sampled && s.seq != publishedSeq) {
    publishedSeq = s.seq;
    // A sample left over from before a failed update is dropped: the gateway would stamp it with the arrival time.
    if (millis() - s.sampledMs < CYCLE_MS) publishTelemetry(s);
  }
  delay(10);  // let the other tasks and the idle task run
}
