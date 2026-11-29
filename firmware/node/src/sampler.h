#pragma once
// Reads the sensors every period on a FreeRTOS task of its own, so loop() (OTA, MQTT) never waits for a slow sensor.
// Only the newest sample is kept, in a one-slot queue that any task may read: loop() publishes it, and the MQTT task
// takes the sensor states from it for the node status. After begin(), only this task reads the sensors.
// It holds a mutex for each read. An OTA update takes that mutex (pause()), so the flash is never written mid-read.
#include <Arduino.h>
#include <esp_task_wdt.h>
#include <freertos/semphr.h>

#include "sensors.h"

namespace sampler {

constexpr uint32_t STACK_BYTES = 4096;
// Above loop() (1) and the MQTT task (2): the DHT driver counts on not being interrupted right after its start signal.
// This starves neither, because the task sleeps whenever it waits for a sensor.
constexpr UBaseType_t PRIORITY = 3;
constexpr BaseType_t CORE = 1;  // the core loop() runs on, away from the Wi-Fi stack on core 0

struct Sample {
  uint32_t seq;        // 0 for the first sample after a boot
  uint32_t sampledMs;  // millis() when the reads finished
  int soilRaw, soilPct;
  float soilTempC, airTempC, airHumidityPct, lux;
  const char *soilFault, *dsFault, *airFault, *lightFault;  // nullptr when the read succeeded
  const char* status[4];                                     // node-status words, indexed by sensors::Sensor
};

static QueueHandle_t newest = nullptr;
static SemaphoreHandle_t sensorLock = nullptr;  // mutex: held during a read, or by loop() for an update
static bool paused = false;                     // loop() holds sensorLock; only loop() touches this
static uint32_t periodMs = 0;
static uint32_t warmupMs = 0;

inline Sample read(uint32_t seq) {
  Sample s = {};
  s.seq = seq;
  sensors::readSoil(s.soilRaw, s.soilPct, s.soilFault);
  sensors::readSoilTemp(s.soilTempC, s.dsFault);
  sensors::readAir(s.airTempC, s.airHumidityPct, s.airFault);
  sensors::readLight(s.lux, s.lightFault);
  for (uint8_t i = 0; i < 4; i++) s.status[i] = sensors::statusOf(static_cast<sensors::Sensor>(i));
  s.sampledMs = millis();
  return s;
}

static void run(void*) {
  esp_task_wdt_add(nullptr);  // a sensor read that hangs restarts the node too
  vTaskDelay(pdMS_TO_TICKS(warmupMs));
  uint32_t seq = 0;
  UBaseType_t leastStackFree = STACK_BYTES;
  TickType_t wake = xTaskGetTickCount();
  for (;;) {
    esp_task_wdt_reset();
    // No waiting: while an update holds the lock this cycle is skipped, and the watchdog is still fed.
    if (xSemaphoreTake(sensorLock, 0) == pdTRUE) {
      const Sample s = read(seq++);
      xSemaphoreGive(sensorLock);
      xQueueOverwrite(newest, &s);
      const UBaseType_t stackFree = uxTaskGetStackHighWaterMark(nullptr);  // in bytes on the ESP32
      if (stackFree < leastStackFree) {
        leastStackFree = stackFree;
        Serial.printf("sampler: %u bytes of stack never used\n", (unsigned)stackFree);
      }
    }
    vTaskDelayUntil(&wake, pdMS_TO_TICKS(periodMs));  // a steady period, however long the reads took
  }
}

// Call once from setup(), after sensors::begin() and esp_task_wdt_init(). The first sample is taken after warmup.
inline void begin(uint32_t period, uint32_t warmup) {
  periodMs = period;
  warmupMs = warmup;
  newest = xQueueCreate(1, sizeof(Sample));
  configASSERT(newest);
  sensorLock = xSemaphoreCreateMutex();
  configASSERT(sensorLock);
  const BaseType_t created = xTaskCreatePinnedToCore(run, "sampler", STACK_BYTES, nullptr, PRIORITY, nullptr, CORE);
  configASSERT(created == pdPASS);
}

// Copies the newest sample, leaving it in place. False until the first one is ready.
inline bool latest(Sample& out) { return xQueuePeek(newest, &out, 0) == pdTRUE; }

// pause() and resume() are for loop() only: a mutex must be released by the task that took it.
// Waits for a read under way to finish; no new one starts until resume(). If the sampler hangs while holding the
// lock, loop() waits here and the watchdog restarts the node.
inline void pause() {
  if (paused) return;
  xSemaphoreTake(sensorLock, portMAX_DELAY);
  paused = true;
}

// Safe without a pause(): an update refused before it started (wrong password) never took the lock.
inline void resume() {
  if (!paused) return;
  paused = false;
  xSemaphoreGive(sensorLock);
}

}  // namespace sampler
