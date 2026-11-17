# firmware/node — sensor node (ESP32 / ESP8266)

PlatformIO project (Arduino framework). Currently a mock-data sketch: **all** sensors (soil moisture, DS18B20, DHT22, BH1750) are simulated in [`src/mock_sensors.h`](src/mock_sensors.h) with slow sine drift, so nothing needs to be wired. Every 5 s it prints one telemetry-shaped JSON line to serial, matching [`node-telemetry.schema.json`](../../contracts/node-gateway/node-telemetry.schema.json). Wi-Fi/MQTT publishing comes later. `soil_moisture_pct` uses placeholder dry/wet calibration constants in `main.cpp`, and `boot` is fixed at 0 until it is kept in NVS.

## Environments

| Env | Board |
|---|---|
| `d1_r1` | Wemos D1 R1 (ESP8266) |
| `node` | ESP32 DevKit (`esp32dev`) |

Pick one with `-e`, e.g. `pio run -e d1_r1`. The serial port is per machine: copy [`platformio.local.ini.example`](platformio.local.ini.example) to `platformio.local.ini` (git-ignored) and set your port (`pio device list`). Without it PlatformIO auto-detects the port.

## Commands

PlatformIO Core is not on `PATH` by default; use `~/.platformio/penv/bin/pio` or `export PATH="$HOME/.platformio/penv/bin:$PATH"`.

```bash
pio run -e d1_r1 -t upload   # flash
pio device monitor           # serial at 115200
```
