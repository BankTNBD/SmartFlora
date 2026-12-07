#pragma once
#include <Arduino.h>
#include <BH1750.h>
#include <DHT.h>
#include <DallasTemperature.h>
#include <OneWire.h>
#include <Wire.h>

namespace sensors {

// GPIO numbers, as printed on an ESP32 DevKit (D27 = GPIO 27).
constexpr uint8_t PIN_DHT = 27;      // AM2301 DATA
constexpr uint8_t PIN_ONEWIRE = 25;  // DS18B20 DATA
constexpr uint8_t PIN_SDA = 21;      // BH1750 SDA
constexpr uint8_t PIN_SCL = 22;      // BH1750 SCL
constexpr uint8_t PIN_SOIL = 34;     // ADC1 only: ADC2 is unusable while Wi-Fi is on
// Raw 12-bit values of a resistive probe (pins S, +, -): about 0 when dry, higher when wet. Wet measured in saturated,
// drained soil, after the reading had settled (about 4 minutes).
constexpr int SOIL_DRY_RAW = 0;
constexpr int SOIL_WET_RAW = 2680;
// DS18B20 at 12 bits converts in at most 750 ms. A delay of N ticks can end almost one tick early, hence the margin.
constexpr uint32_t DS_CONVERSION_MS = 760;

enum Sensor : uint8_t { DS18B20, SOIL, DHT22, BH1750_ };  // order of node-status "sensors"

static DHT dht(PIN_DHT, DHT21);  // AM2301 is a DHT21
static OneWire oneWire(PIN_ONEWIRE);
static DallasTemperature ds(&oneWire);
static BH1750 lightMeter;
static bool lightReady = false;
static const char* state[4] = {"absent", "absent", "absent", "absent"};

// Result of the latest read, in the vocabulary of node-status ("ok" / "fault" / "absent").
inline const char* statusOf(Sensor s) { return state[s]; }

static void mark(Sensor s, const char* fault) {
  state[s] = !fault ? "ok" : (strcmp(fault, "disconnected") == 0 ? "absent" : "fault");
}

inline void begin() {
  Wire.begin(PIN_SDA, PIN_SCL);
  dht.begin();
  ds.begin();
  ds.setWaitForConversion(false);  // the library waits by spinning; readSoilTemp() sleeps instead
  lightReady = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE);
}

// Sleeps for the conversion, leaving the CPU to the other tasks.
inline bool readSoilTemp(float& c, const char*& fault) {
  ds.requestTemperatures();
  vTaskDelay(pdMS_TO_TICKS(DS_CONVERSION_MS));
  c = ds.getTempCByIndex(0);
  fault = nullptr;
  if (c == DEVICE_DISCONNECTED_C) fault = "disconnected";      // -127: no device, or the pull-up is missing
  else if (c == 85.0f) fault = "no_response";                  // power-on value: the conversion never ran
  mark(DS18B20, fault);
  return !fault;
}

inline bool readAir(float& tempC, float& humidityPct, const char*& fault) {
  tempC = dht.readTemperature();
  humidityPct = dht.readHumidity();
  fault = (isnan(tempC) || isnan(humidityPct)) ? "no_response" : nullptr;  // the library cannot tell CRC from timeout
  mark(DHT22, fault);
  return !fault;
}

inline bool readLight(float& lux, const char*& fault) {
  fault = nullptr;
  if (!lightReady) lightReady = lightMeter.begin(BH1750::CONTINUOUS_HIGH_RES_MODE);  // pick it up if plugged in late
  if (!lightReady) {
    fault = "disconnected";
  } else {
    lux = lightMeter.readLightLevel();
    if (lux < 0) fault = "no_response";
  }
  mark(BH1750_, fault);
  return !fault;
}

// The ADC is noisy, so average a burst of reads.
inline bool readSoil(int& raw, int& pct, const char*& fault) {
  long sum = 0;
  for (int i = 0; i < 16; i++) {
    sum += analogRead(PIN_SOIL);
    delay(1);
  }
  raw = (int)(sum / 16);
  pct = constrain(map(raw, SOIL_DRY_RAW, SOIL_WET_RAW, 0, 100), 0, 100);
  // An unpowered or unplugged probe reads 0. A bone-dry resistive one can too; reporting that as a fault is the safe
  // side, since auto mode does not water on a missing value.
  fault = (raw <= 2) ? "disconnected" : nullptr;
  mark(SOIL, fault);
  return !fault;
}

}  // namespace sensors
