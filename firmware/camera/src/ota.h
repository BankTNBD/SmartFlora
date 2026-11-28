#pragma once
// Over-the-air updates with ArduinoOTA: `pio run -e cam_ota -t upload` pushes a build from a computer on the same LAN.
// OTA stays off unless secrets.h sets a non-empty OTA_PASSWORD, so the camera never accepts an image without a password.
#include <Arduino.h>
#include <ArduinoOTA.h>
#include <ESPmDNS.h>
#include <WiFi.h>

#include "secrets.h"

#ifndef OTA_PASSWORD
#define OTA_PASSWORD ""  // a secrets.h without the setting
#endif

#ifdef OTA_UPLOAD  // set by env:cam_ota
// A build without a password switches OTA off, so the update after it would need the USB cable.
static_assert(sizeof(OTA_PASSWORD) > 1, "set OTA_PASSWORD in src/secrets.h before uploading over the air");
#endif

namespace ota {

constexpr bool ENABLED = sizeof(OTA_PASSWORD) > 1;  // sizeof counts the terminating NUL
static bool listening = false;
static const char* version = "";

// Call once from setup(). The hostname is also the mDNS name: <hostname>.local. beforeUpdate runs when a transfer is
// about to start; afterFailure runs on every failed update, also one refused before beforeUpdate (wrong password).
inline void begin(const char* hostname, const char* fwVersion, void (*beforeUpdate)(), void (*afterFailure)()) {
  if (!ENABLED) {
    Serial.println("OTA off: OTA_PASSWORD is empty");
    return;
  }
  version = fwVersion;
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
// the camera), so no picture is taken or published in the middle of it.
inline void handle() {
  if (!ENABLED) return;
  if (!listening) {
    if (WiFi.status() != WL_CONNECTED) return;
    ArduinoOTA.begin();
    // The camera publishes no status message, so the running version is announced with the OTA service.
    MDNS.addServiceTxt("arduino", "tcp", "fw_version", version);
    listening = true;
    Serial.printf("OTA ready: %s.local (%s)\n", ArduinoOTA.getHostname().c_str(), WiFi.localIP().toString().c_str());
  }
  ArduinoOTA.handle();
}

}  // namespace ota
