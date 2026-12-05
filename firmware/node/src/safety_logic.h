#pragma once
// What the safety inputs mean (safety.h reads them). No Arduino code here, so it can be tested on a computer
// (../test_host). Times are in ms and may wrap.
#include <stdint.h>

namespace safety {

constexpr uint32_t RESET_HOLD_MS = 3000;   // the button held this long releases the emergency stop
constexpr uint32_t REFILL_HOLD_MS = 5000;  // the float switch must report water this long: it bobs while filling
constexpr uint32_t NO_DEADLINE = UINT32_MAX;

inline uint32_t timeLeft(uint32_t now, uint32_t since, uint32_t hold) {
  return now - since >= hold ? 0 : hold - (now - since);
}

// The emergency stop. A press latches it, and letting go changes nothing. To release it, press again and hold for
// RESET_HOLD_MS: a tap while it is latched does nothing.
class StopLatch {
 public:
  explicit StopLatch(bool latched = false) : latched_(latched) {}

  // The debounced state of the button. True when latched() changed.
  bool button(bool pressed, uint32_t now) {
    if (pressed == pressed_) return false;
    pressed_ = pressed;
    resetting_ = pressed && latched_;
    since_ = now;
    if (!pressed || latched_) return false;
    latched_ = true;
    return true;
  }

  // True when a long enough press has just released the latch.
  bool poll(uint32_t now) {
    if (!resetting_ || timeLeft(now, since_, RESET_HOLD_MS)) return false;
    resetting_ = false;
    latched_ = false;
    return true;
  }

  // How long until poll() could change something.
  uint32_t waitMs(uint32_t now) const { return resetting_ ? timeLeft(now, since_, RESET_HOLD_MS) : NO_DEADLINE; }

  bool latched() const { return latched_; }

 private:
  bool latched_;
  bool pressed_ = false;
  bool resetting_ = false;
  uint32_t since_ = 0;
};

// The float switch. Low water counts at once; water counts as back after REFILL_HOLD_MS without a low reading.
class FloatGuard {
 public:
  // The debounced state of the switch. True when low() changed.
  bool reading(bool lowNow, uint32_t now) {
    if (lowNow) {
      refilling_ = false;
      if (low_) return false;
      low_ = true;
      return true;
    }
    if (low_ && !refilling_) {
      refilling_ = true;
      since_ = now;
    }
    return false;
  }

  bool poll(uint32_t now) {
    if (!refilling_ || timeLeft(now, since_, REFILL_HOLD_MS)) return false;
    refilling_ = false;
    low_ = false;
    return true;
  }

  uint32_t waitMs(uint32_t now) const { return refilling_ ? timeLeft(now, since_, REFILL_HOLD_MS) : NO_DEADLINE; }

  bool low() const { return low_; }

 private:
  bool low_ = false;
  bool refilling_ = false;
  uint32_t since_ = 0;
};

}  // namespace safety
