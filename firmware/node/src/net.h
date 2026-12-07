#pragma once
// Which Wi-Fi to join and where the gateway is, so the board can move between networks without being reflashed.
// secrets.h may add networks to the first one; the gateway is found by its mDNS name, with MQTT_HOST as the fallback.
// Everything here is called from setup() or loop(). The Wi-Fi part never waits.
#include <Arduino.h>
#include <ESPmDNS.h>
#include <WiFi.h>
#include <espMqttClient.h>

#include "ota.h"
#include "secrets.h"

#ifndef WIFI_MORE_NETWORKS
#define WIFI_MORE_NETWORKS  // e.g. {"hotspot", "password"}, {"lab", "password"}
#endif
#ifndef MQTT_HOSTNAME
#define MQTT_HOSTNAME "smartflora-gw"  // the Pi's hostname, without ".local"; "" uses MQTT_HOST only
#endif

namespace net {

struct Network {
  const char *ssid, *password;
};
static const Network NETWORKS[] = {{WIFI_SSID, WIFI_PASSWORD}, WIFI_MORE_NETWORKS};
constexpr size_t COUNT = sizeof(NETWORKS) / sizeof(NETWORKS[0]);
constexpr uint32_t JOIN_MS = 15000;   // a network that has not let us in by now is passed over
constexpr uint32_t LOOKUP_MS = 1500;  // well under one sampling cycle, as loop() waits for the answer
constexpr uint16_t MQTT_PORT = 1883;

static size_t current = 0;
static uint32_t triedMs = 0;
static bool wasConnected = false;

// Call from setup() in place of WiFi.mode().
inline void init() {
  WiFi.persistent(false);  // before mode(): trying one network after another must not write the flash each time
  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(false);  // maintain() does the retrying, and moves on to the next network
}

// Starts joining the current network.
inline void join() {
  Serial.printf("Wi-Fi: joining %s\n", NETWORKS[current].ssid);
  WiFi.disconnect();
  WiFi.begin(NETWORKS[current].ssid, NETWORKS[current].password);
  triedMs = millis();
}

// Call on every pass of loop(). A dropped network is tried again first, then the others in turn.
inline void maintain() {
  if (WiFi.status() == WL_CONNECTED) {
    if (!wasConnected) {
      Serial.printf("Wi-Fi: on %s as %s\n", NETWORKS[current].ssid, WiFi.localIP().toString().c_str());
    }
    wasConnected = true;
  } else if (wasConnected) {
    wasConnected = false;
    join();
  } else if (millis() - triedMs >= JOIN_MS) {
    current = (current + 1) % COUNT;
    join();
  }
}

// Points the MQTT client at the gateway, before each connect: its address on this network may be new.
inline void findGateway(espMqttClient& mqtt, const char* ownName) {
  IPAddress ip;
  if (sizeof(MQTT_HOSTNAME) > 1) {
    static bool mdnsUp = ota::ENABLED;  // ArduinoOTA starts mDNS itself
    if (!mdnsUp) mdnsUp = MDNS.begin(ownName);
    if (mdnsUp) ip = MDNS.queryHost(MQTT_HOSTNAME, LOOKUP_MS);
  }
  if (static_cast<uint32_t>(ip) != 0) {
    Serial.printf("gateway: %s.local is %s\n", MQTT_HOSTNAME, ip.toString().c_str());
    mqtt.setServer(ip, MQTT_PORT);
  } else {
    Serial.printf("gateway: using %s\n", MQTT_HOST);
    mqtt.setServer(MQTT_HOST, MQTT_PORT);
  }
}

}  // namespace net
