#pragma once
// Over-the-air updates with ArduinoOTA: `pio run -e node_ota -t upload` pushes a build from a computer on the same LAN.
// OTA stays off unless secrets.h sets a non-empty OTA_PASSWORD, so a node never accepts an image without a password.
#include <Arduino.h>
#include <ArduinoOTA.h>
#include <WiFi.h>

#include "secrets.h"

#ifndef OTA_PASSWORD
#define OTA_PASSWORD ""  // a secrets.h without the setting
#endif

#ifdef OTA_UPLOAD  // set by env:node_ota
// A build without a password switches OTA off, so the update after it would need the USB cable.
static_assert(sizeof(OTA_PASSWORD) > 1, "set OTA_PASSWORD in src/secrets.h before uploading over the air");
#endif

namespace ota {

constexpr bool ENABLED = sizeof(OTA_PASSWORD) > 1;  // sizeof counts the terminating NUL
static bool listening = false;

// Call once from setup(). The hostname is also the mDNS name: <hostname>.local. beforeUpdate runs when a transfer is
// about to start; afterFailure runs on every failed update, also one refused before beforeUpdate (wrong password).
inline void begin(const char* hostname, void (*beforeUpdate)(), void (*afterFailure)()) {
  if (!ENABLED) {
    Serial.println("OTA off: OTA_PASSWORD is empty");
    return;
  }
  ArduinoOTA.setHostname(hostname);
  ArduinoOTA.setPassword(OTA_PASSWORD);
  ArduinoOTA.onStart([beforeUpdate] {
    Serial.println("OTA: receiving");
    beforeUpdate();
  });
  ArduinoOTA.onProgress([](unsigned, unsigned) { feedLoopWDT(); });  // a transfer outlasts the watchdog timeout
  ArduinoOTA.onEnd([] { Serial.println("OTA: done, restarting"); });
  ArduinoOTA.onError([afterFailure](ota_error_t e) {
    Serial.printf("OTA: failed (error %u)\n", (unsigned)e);
    afterFailure();
  });
}

// Call on every pass of loop(). Once a transfer starts, this does not return until it ends (a successful one restarts
// the node), so nothing is published in the middle of it.
inline void handle() {
  if (!ENABLED) return;
  if (!listening) {
    if (WiFi.status() != WL_CONNECTED) return;
    ArduinoOTA.begin();
    listening = true;
    Serial.printf("OTA ready: %s.local (%s)\n", ArduinoOTA.getHostname().c_str(), WiFi.localIP().toString().c_str());
  }
  ArduinoOTA.handle();
}

}  // namespace ota
