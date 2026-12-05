// Sensor node (ESP32): real AM2301 (DHT21), DS18B20, BH1750 and soil moisture sensors.
// Publishes to the gateway's Mosquitto as defined in contracts/node-gateway:
//   smartflora/v1/{node_id}/telemetry  QoS 1, not retained, every CYCLE_MS, and again until acknowledged
//   smartflora/v1/{node_id}/ack        subscribed: the gateway is done with a sample
//   smartflora/v1/{node_id}/status     QoS 1, retained: "online" on connect, "offline" as the Last Will
//   smartflora/v1/{node_id}/safety     QoS 1, retained: the emergency stop and float switch, on change and on connect
// Each telemetry line is also printed to serial.
// The sensors are read on a task of their own (sampler.h); loop() handles OTA and MQTT, and delivers the samples: they
// wait in a buffer (delivery.h) until the gateway acknowledges them, so an outage of Wi-Fi or the gateway loses none.
// The emergency stop button and the float switch come in by interrupt, on a task above all others (safety.h).
// New firmware can be pushed over Wi-Fi (ota.h).
// The task watchdog restarts the board if loop() or the sampler task hangs.
#include <Arduino.h>
#include <Preferences.h>
#include <WiFi.h>
#include <esp_task_wdt.h>
#include <espMqttClient.h>
#include <freertos/queue.h>

#include "delivery.h"
#include "ota.h"
#include "safety.h"
#include "sampler.h"
#include "secrets.h"  // copy secrets.example.h
#include "sensors.h"

constexpr uint32_t CYCLE_MS = 5000;
constexpr uint32_t WARMUP_MS = 2000;  // the DHT21 needs about 2 s after power-up before its first read
constexpr uint32_t RECONNECT_MS = 5000;
constexpr uint32_t WATCHDOG_S = 30;  // loop() or the sampler stalled for this long restarts the node
constexpr size_t BACKLOG = 720;      // samples kept while they cannot be delivered: one hour, about 46 KB of RAM
constexpr size_t JSON_BYTES = 640;   // one telemetry message
constexpr char FW_VERSION[] = "0.6.0";  // raise on every release: node status reports it

// espMqttClient keeps pointers to the client id, topic and Last Will payload, so these must outlive it.
char nodeId[18];  // "node-" + 12 hex digits
char topicTelemetry[48];
char topicStatus[48];
char topicAck[48];
char topicSafety[48];
char willPayload[64];

struct Ack {
  uint32_t boot, seq;
  bool rejected;
};

// The client runs on a FreeRTOS task of its own, so loop() must not call mqtt.loop(): two tasks would then drive one
// connection. The task ranks above loop() (priority 1) on the same core, so loop() cannot call connect() between the
// task seeing "disconnected" and suspending itself, which would lose the wake-up.
espMqttClient mqtt(/*priority=*/2, /*core=*/1);
uint32_t boot = 0;
uint32_t queuedSeq = UINT32_MAX;  // no sample yet
uint32_t lastConnectMs = 0;
delivery::Queue<sampler::Sample, BACKLOG> backlog;  // loop() only
QueueHandle_t acks = nullptr;                       // from the MQTT task to loop()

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

// Runs on the safety task. Retained, so the gateway also learns it after its own restart; while there is no broker,
// nothing is queued and the state goes out on the next connect.
void publishSafety(bool estop, bool waterLow) {
  char json[96];
  snprintf(json, sizeof(json), "{\"node_id\":\"%s\",\"estop\":%s,\"water_low\":%s}", nodeId,
           estop ? "true" : "false", waterLow ? "true" : "false");
  mqtt.publish(topicSafety, 1, true, json);
}

// A failed sensor is sent as null, never 0 (contracts/README.md).
void number(char* out, size_t n, bool ok, const char* fmt, double v) {
  if (ok) snprintf(out, n, fmt, v);
  else snprintf(out, n, "null");
}

// age_s tells the gateway how late the sample is, as the node has no clock to stamp it with.
void formatTelemetry(const sampler::Sample& s, uint32_t now, char (&json)[JSON_BYTES]) {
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

  snprintf(json, sizeof(json),
           "{\"node_id\":\"%s\",\"boot\":%lu,\"seq\":%lu,\"age_s\":%lu,\"uptime_s\":%lu,\"readings\":{"
           "\"soil_moisture_pct\":%s,\"soil_moisture_raw\":%s,\"soil_temp_c\":%s,"
           "\"air_temp_c\":%s,\"air_humidity_pct\":%s,\"light_lux\":%s},\"faults\":[%s]}",
           nodeId, (unsigned long)boot, (unsigned long)s.seq, (unsigned long)((now - s.sampledMs) / 1000),
           (unsigned long)(s.sampledMs / 1000), vPct, vRaw, vSoilT, vAirT, vHum, vLux, faults);
}

// A new sample joins the backlog, and is printed to serial whether or not it can be sent.
void keep(const sampler::Sample& s) {
  backlog.push(s);
  char json[JSON_BYTES];
  formatTelemetry(s, millis(), json);
  Serial.println(json);
  if (backlog.size() > 1) {
    Serial.printf("backlog: %u samples not acknowledged, %lu lost to a full buffer\n", (unsigned)backlog.size(),
                  (unsigned long)backlog.dropped());
  }
}

// Takes in the acks, then sends the oldest sample of the backlog if it is due.
void deliver() {
  Ack ack;
  while (xQueueReceive(acks, &ack, 0) == pdTRUE) {
    if (ack.boot == boot && backlog.ack(ack.seq) && ack.rejected) {
      Serial.printf("gateway rejected sample %lu\n", (unsigned long)ack.seq);
    }
  }
  if (!mqtt.connected()) {
    backlog.reset();
    return;
  }
  const uint32_t now = millis();
  const sampler::Sample* s = backlog.due(now);
  if (!s) return;
  char json[JSON_BYTES];
  formatTelemetry(*s, now, json);
  if (mqtt.publish(topicTelemetry, 1, false, json)) backlog.sent(now);
}

// Runs on the MQTT task, so it only hands the ack over to loop().
void onMessage(const espMqttClientTypes::MessageProperties&, const char* topic, const uint8_t* payload, size_t len,
               size_t index, size_t total) {
  char json[160];
  if (strcmp(topic, topicAck) != 0 || index != 0 || len != total || len >= sizeof(json)) return;
  memcpy(json, payload, len);
  json[len] = '\0';
  Ack ack;
  if (!delivery::jsonUint(json, "boot", ack.boot) || !delivery::jsonUint(json, "seq", ack.seq)) return;
  ack.rejected = strstr(json, "\"rejected\"") != nullptr;
  xQueueSend(acks, &ack, 0);  // if full, the sample is sent again and the gateway acknowledges it again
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
  snprintf(topicAck, sizeof(topicAck), "smartflora/v1/%s/ack", nodeId);
  snprintf(topicSafety, sizeof(topicSafety), "smartflora/v1/%s/safety", nodeId);
  snprintf(willPayload, sizeof(willPayload), "{\"node_id\":\"%s\",\"state\":\"offline\"}", nodeId);

  mqtt.setServer(MQTT_HOST, 1883);
  mqtt.setClientId(nodeId);
  mqtt.setCredentials(MQTT_USER, MQTT_PASSWORD);
  mqtt.setWill(topicStatus, 1, true, willPayload);
  acks = xQueueCreate(4, sizeof(Ack));
  configASSERT(acks);
  mqtt.onConnect([](bool) {
    mqtt.subscribe(topicAck, 1);
    publishOnline();
    safety::republish();
  });
  mqtt.onMessage(onMessage);
  ota::begin(nodeId, sampler::pause, sampler::resume);
  safety::begin(publishSafety);  // before Wi-Fi: the button works from the start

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
  if (sampled && s.seq != queuedSeq) {
    queuedSeq = s.seq;
    keep(s);
  }
  // The first connect waits for the first sample: the retained node status takes the sensor states from it.
  if (sampled && WiFi.status() == WL_CONNECTED && mqtt.disconnected() && now - lastConnectMs >= RECONNECT_MS) {
    lastConnectMs = now;
    // Drops the copies the client still holds: their age_s is out of date, and the backlog has every sample.
    mqtt.clearQueue(true);
    mqtt.connect();
  }
  deliver();
  delay(10);  // let the other tasks and the idle task run
}
