#pragma once
// Store and forward for telemetry: samples wait here until the gateway acknowledges them (contracts/README.md).
// The oldest one is sent and, without an ack, sent again after a growing wait. One is in flight at a time, so the
// gateway gets them in order. Only loop() may use a Queue. No Arduino code here, so it can be tested on a computer
// (../test_host).
#include <stdint.h>
#include <stdlib.h>
#include <string.h>

namespace delivery {

constexpr uint32_t FIRST_RETRY_MS = 5000;
constexpr uint32_t MAX_RETRY_MS = 30000;

// A ring buffer in RAM: what is in it is lost on a restart. When full, the oldest sample makes room for the newest.
// T needs a member `seq`.
template <typename T, size_t N>
class Queue {
 public:
  void push(const T& item) {
    if (count_ == N) {
      removeFront();
      dropped_++;
    }
    items_[(head_ + count_) % N] = item;
    count_++;
  }

  // The sample to send now: the oldest one, unless it is still waiting for its ack. nullptr when there is none.
  const T* due(uint32_t now) const {
    if (count_ == 0 || (waiting_ && now - sentAt_ < timeout_)) return nullptr;
    return &items_[head_];
  }

  // Call once the sample from due() has been handed to the MQTT client.
  void sent(uint32_t now) {
    timeout_ = timeout_ == 0 ? FIRST_RETRY_MS : (timeout_ >= MAX_RETRY_MS / 2 ? MAX_RETRY_MS : timeout_ * 2);
    sentAt_ = now;
    waiting_ = true;
  }

  // The gateway is done with sample seq. False for anything but the oldest sample, e.g. a second ack for one already
  // removed.
  bool ack(uint32_t seq) {
    if (count_ == 0 || items_[head_].seq != seq) return false;
    removeFront();
    return true;
  }

  // The connection dropped: the oldest sample is due again as soon as it is back.
  void reset() {
    waiting_ = false;
    timeout_ = 0;
  }

  size_t size() const { return count_; }
  uint32_t dropped() const { return dropped_; }  // samples lost to a full buffer

 private:
  void removeFront() {
    head_ = (head_ + 1) % N;
    count_--;
    reset();
  }

  T items_[N];
  size_t head_ = 0;
  size_t count_ = 0;
  uint32_t dropped_ = 0;
  uint32_t sentAt_ = 0;
  uint32_t timeout_ = 0;  // 0 until the oldest sample has been sent
  bool waiting_ = false;
};

// Reads "key": <unsigned integer> from the flat JSON object of a node-ack. False when the key or the number is missing.
inline bool jsonUint(const char* json, const char* key, uint32_t& out) {
  const size_t keyLen = strlen(key);
  for (const char* p = strchr(json, '"'); p; p = strchr(p + 1, '"')) {
    if (strncmp(p + 1, key, keyLen) != 0 || p[1 + keyLen] != '"') continue;
    const char* v = p + keyLen + 2;
    while (*v == ' ') v++;
    if (*v != ':') continue;
    do v++;
    while (*v == ' ');
    if (*v < '0' || *v > '9') return false;
    out = static_cast<uint32_t>(strtoul(v, nullptr, 10));
    return true;
  }
  return false;
}

}  // namespace delivery
