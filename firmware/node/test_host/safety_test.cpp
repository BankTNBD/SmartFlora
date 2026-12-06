// Tests of src/safety_logic.h, on a computer:
//   c++ -std=c++17 -Wall -Wextra -o /tmp/safety_test test_host/safety_test.cpp && /tmp/safety_test
#include <stdio.h>
#include <stdlib.h>

#include "../src/safety_logic.h"

#define CHECK(x)                                              \
  do {                                                        \
    if (!(x)) {                                               \
      printf("safety: line %d failed: %s\n", __LINE__, #x);   \
      exit(1);                                                \
    }                                                         \
  } while (0)

using namespace safety;

static void aPressLatchesAndReleasingKeepsIt() {
  StopLatch s;
  CHECK(!s.latched() && s.waitMs(0) == NO_DEADLINE);
  CHECK(!s.button(false, 10));
  CHECK(s.button(true, 1000) && s.latched());
  // the press that latched it never releases it, however long it lasts
  CHECK(s.waitMs(1000) == NO_DEADLINE && !s.poll(60000) && s.latched());
  CHECK(!s.button(false, 60001) && s.latched());
}

static void aLongSecondPressReleases() {
  StopLatch s;
  s.button(true, 0);
  s.button(false, 100);
  CHECK(!s.button(true, 5000) && s.latched());
  CHECK(s.waitMs(6000) == RESET_HOLD_MS - 1000);
  CHECK(!s.poll(5000 + RESET_HOLD_MS - 1) && s.latched());
  CHECK(s.waitMs(5000 + RESET_HOLD_MS) == 0);
  CHECK(s.poll(5000 + RESET_HOLD_MS) && !s.latched());
  CHECK(!s.button(false, 9000) && !s.latched() && s.waitMs(9000) == NO_DEADLINE);
  CHECK(s.button(true, 9500) && s.latched());  // and it can be latched again
}

static void aShortSecondPressDoesNothing() {
  StopLatch s;
  s.button(true, 0);
  s.button(false, 100);
  s.button(true, 200);
  s.button(false, 200 + RESET_HOLD_MS - 1);
  CHECK(!s.poll(100000) && s.latched());
  // two short presses do not add up
  s.button(true, 101000);
  CHECK(!s.poll(101000 + RESET_HOLD_MS - 1) && s.latched());
}

static void aRememberedStopStaysUntilHeld() {
  StopLatch s(true);
  CHECK(s.latched() && !s.button(false, 0) && !s.poll(100000));
  s.button(true, 100000);
  CHECK(s.poll(100000 + RESET_HOLD_MS) && !s.latched());
}

static void theClockMayWrap() {
  StopLatch s(true);
  const uint32_t start = UINT32_MAX - 1000;
  s.button(true, start);
  CHECK(!s.poll(start + RESET_HOLD_MS - 1));
  CHECK(s.poll(start + RESET_HOLD_MS));
}

static void lowWaterAtOnceRefillAfterAWhile() {
  FloatGuard f;
  CHECK(!f.low() && !f.reading(false, 0) && f.waitMs(0) == NO_DEADLINE);
  CHECK(f.reading(true, 100) && f.low());
  CHECK(!f.reading(false, 1000) && f.low() && f.waitMs(1000) == REFILL_HOLD_MS);
  CHECK(!f.reading(true, 2000) && f.low() && f.waitMs(2000) == NO_DEADLINE);  // it bobbed back
  f.reading(false, 3000);
  f.reading(false, 4000);  // a second reading does not restart the wait
  CHECK(!f.poll(3000 + REFILL_HOLD_MS - 1) && f.low());
  CHECK(f.poll(3000 + REFILL_HOLD_MS) && !f.low() && f.waitMs(9000) == NO_DEADLINE);
}

int main() {
  aPressLatchesAndReleasingKeepsIt();
  aLongSecondPressReleases();
  aShortSecondPressDoesNothing();
  aRememberedStopStaysUntilHeld();
  theClockMayWrap();
  lowWaterAtOnceRefillAfterAWhile();
  printf("safety: all tests passed\n");
  return 0;
}
