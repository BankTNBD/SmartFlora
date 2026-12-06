#pragma once
// The emergency stop button and the float switch, read by interrupt. An edge on either pin runs onEdge(), which only
// wakes the safety task; the task, blocked until then, does the rest: debounce, the rules in safety_logic.h, the LED,
// NVS and the message to the gateway. Nothing polls the pins.
#include <Arduino.h>
#include <Preferences.h>
#include <esp_timer.h>
#include <freertos/task.h>

#include "safety_logic.h"

namespace safety {

// Both switches go to GND and use the internal pull-up, so an unconnected pin reads as "not pressed" and "water ok".
constexpr uint8_t PIN_STOP = 32;   // push button, closed while pressed
constexpr uint8_t PIN_FLOAT = 33;  // float switch, closed while the water is low
constexpr uint8_t PIN_LED = 2;     // the DevKit's own LED, lit while the emergency stop is latched

constexpr uint32_t STACK_BYTES = 4096;
// Above every other task of this firmware: a stop must not wait for a sensor read. A DHT read it cuts into fails once.
constexpr UBaseType_t PRIORITY = 4;
constexpr BaseType_t CORE = 1;
constexpr uint32_t DEBOUNCE_MS = 30;  // the contacts have settled after this long without an edge
constexpr uint32_t MAX_BOUNCES = 10;  // a line that never settles is read anyway

constexpr uint32_t EDGE = 1;       // notification bits
constexpr uint32_t REPUBLISH = 2;  // the gateway should hear the state again

using Publish = void (*)(bool estop, bool waterLow);

static TaskHandle_t task = nullptr;
static Publish publish = nullptr;
static volatile uint32_t edgeUs = 0;  // when the latest edge came in, to report how fast the task took over

static void IRAM_ATTR onEdge() {
  edgeUs = static_cast<uint32_t>(esp_timer_get_time());
  BaseType_t woken = pdFALSE;
  xTaskNotifyFromISR(task, EDGE, eSetBits, &woken);
  if (woken) portYIELD_FROM_ISR();
}

static void remember(bool latched) {
  Preferences prefs;
  prefs.begin("safety", false);
  prefs.putBool("stop", latched);
  prefs.end();
}

static bool remembered() {
  Preferences prefs;
  prefs.begin("safety", false);
  const bool latched = prefs.getBool("stop", false);
  prefs.end();
  return latched;
}

static void run(void*) {
  StopLatch stop(remembered());  // a restart does not release the stop
  FloatGuard water;
  digitalWrite(PIN_LED, stop.latched());
  uint32_t bits = EDGE;  // look at the pins once at the start
  for (;;) {
    if (bits & EDGE) {
      if (edgeUs) Serial.printf("safety: task running %lu us after the interrupt\n",
                                (unsigned long)(static_cast<uint32_t>(esp_timer_get_time()) - edgeUs));
      uint32_t more = 0;
      for (uint32_t i = 0; i < MAX_BOUNCES && xTaskNotifyWait(0, UINT32_MAX, &more, pdMS_TO_TICKS(DEBOUNCE_MS)); i++) {
        bits |= more;
      }
      edgeUs = 0;
    }
    uint32_t now = millis();
    bool stopChanged = stop.button(digitalRead(PIN_STOP) == LOW, now);
    stopChanged |= stop.poll(now);
    bool waterChanged = water.reading(digitalRead(PIN_FLOAT) == LOW, now);
    waterChanged |= water.poll(now);
    if (stopChanged) {
      digitalWrite(PIN_LED, stop.latched());
      remember(stop.latched());
      Serial.println(stop.latched() ? "safety: EMERGENCY STOP" : "safety: emergency stop released");
    }
    if (waterChanged) Serial.println(water.low() ? "safety: float switch reports low water" : "safety: water is back");
    // This task is the only one that publishes the state, so an older state can never overtake a newer one.
    if (stopChanged || waterChanged || (bits & REPUBLISH)) publish(stop.latched(), water.low());

    now = millis();
    const uint32_t wait = min(stop.waitMs(now), water.waitMs(now));
    bits = 0;
    xTaskNotifyWait(0, UINT32_MAX, &bits, wait == NO_DEADLINE ? portMAX_DELAY : pdMS_TO_TICKS(wait) + 1);
  }
}

// Call once from setup(). send publishes the state to the gateway; it runs on the safety task.
inline void begin(Publish send) {
  publish = send;
  pinMode(PIN_STOP, INPUT_PULLUP);
  pinMode(PIN_FLOAT, INPUT_PULLUP);
  pinMode(PIN_LED, OUTPUT);
  const BaseType_t created = xTaskCreatePinnedToCore(run, "safety", STACK_BYTES, nullptr, PRIORITY, &task, CORE);
  configASSERT(created == pdPASS);
  attachInterrupt(digitalPinToInterrupt(PIN_STOP), onEdge, CHANGE);
  attachInterrupt(digitalPinToInterrupt(PIN_FLOAT), onEdge, CHANGE);
}

// Safe from any task, e.g. on every MQTT connect.
inline void republish() {
  if (task) xTaskNotify(task, REPUBLISH, eSetBits);
}

}  // namespace safety
