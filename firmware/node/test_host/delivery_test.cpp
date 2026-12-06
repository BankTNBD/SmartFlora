// Tests of ../src/delivery.h on a computer, from firmware/node:
//   c++ -std=c++17 -Wall -Wextra -o /tmp/delivery_test test_host/delivery_test.cpp && /tmp/delivery_test
#include <assert.h>
#include <stdio.h>

#include <initializer_list>

#include "../src/delivery.h"

struct Item {
  uint32_t seq;
};

using Queue = delivery::Queue<Item, 3>;

static void waitsForTheAckAndRetriesWithBackoff() {
  Queue q;
  assert(!q.due(0));
  q.push({0});
  q.push({1});
  uint32_t t = 100;
  for (uint32_t wait : {5000u, 10000u, 20000u, 30000u, 30000u}) {
    assert(q.due(t)->seq == 0);
    q.sent(t);
    assert(!q.due(t));
    assert(!q.due(t + wait - 1));
    t += wait;
    assert(q.due(t)->seq == 0);
  }
}

static void ackRemovesOnlyTheOldest() {
  Queue q;
  q.push({0});
  q.push({1});
  q.sent(0);
  assert(!q.ack(1));
  assert(q.ack(0));
  assert(!q.ack(0));  // a second ack for the same sample
  assert(q.due(1)->seq == 1);  // the next one goes at once
  q.sent(1);
  assert(!q.due(5000) && q.due(5001));  // and starts from the first wait again
  assert(q.ack(1));
  assert(q.size() == 0 && !q.due(9999) && !q.ack(1));
}

static void fullBufferDropsTheOldest() {
  Queue q;
  q.push({0});
  q.sent(0);
  for (uint32_t seq = 1; seq < 5; seq++) q.push({seq});
  assert(q.size() == 3 && q.dropped() == 2);
  assert(q.due(1)->seq == 2);  // not held back by the wait of the dropped one
  for (uint32_t seq = 2; seq < 5; seq++) assert(q.ack(seq));
  assert(q.size() == 0);
}

static void reconnectSendsAtOnce() {
  Queue q;
  q.push({0});
  q.sent(0);
  q.sent(5000);
  q.reset();
  assert(q.due(5001)->seq == 0);
  q.sent(5001);
  assert(q.due(10001));  // the first wait again
}

static void survivesTheMillisWrap() {
  Queue q;
  q.push({0});
  q.sent(UINT32_MAX - 1000);
  assert(!q.due(3000));
  assert(q.due(4000));
}

static void readsTheAck() {
  const char* ack = "{\"node_id\": \"node-a4cf12b07e10\", \"boot\": 7, \"seq\":4294967295, \"status\": \"accepted\"}";
  uint32_t v = 0;
  assert(delivery::jsonUint(ack, "boot", v) && v == 7);
  assert(delivery::jsonUint(ack, "seq", v) && v == 4294967295u);
  assert(!delivery::jsonUint(ack, "age_s", v));
  assert(!delivery::jsonUint(ack, "status", v));
  assert(!delivery::jsonUint("{\"seq\":-1}", "seq", v));
  assert(!delivery::jsonUint("{\"seq\"", "seq", v));
  assert(delivery::jsonUint("{\"a\":\"seq\",\"seq\" : 3}", "seq", v) && v == 3);
}

int main() {
  waitsForTheAckAndRetriesWithBackoff();
  ackRemovesOnlyTheOldest();
  fullBufferDropsTheOldest();
  reconnectSendsAtOnce();
  survivesTheMillisWrap();
  readsTheAck();
  puts("delivery: all tests passed");
}
