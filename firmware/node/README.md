# firmware/node — sensor node (ESP32 / ESP8266)

PlatformIO project (Arduino framework). Currently a mock-data sketch: **all** sensors (soil moisture, DS18B20, DHT22, BH1750) are simulated in [`src/mock_sensors.h`](src/mock_sensors.h) with slow sine drift, so nothing needs to be wired. Every 5 s it publishes telemetry to the gateway's Mosquitto (`smartflora/v1/{node_id}/telemetry`) and prints the same JSON line to serial, matching [`node-telemetry.schema.json`](../../contracts/node-gateway/node-telemetry.schema.json). It also publishes a retained `online` status on connect, with an `offline` Last Will ([`node-status.schema.json`](../../contracts/node-gateway/node-status.schema.json)); the three mocked sensors are reported as `absent`. `soil_moisture_pct` uses placeholder dry/wet calibration constants in `main.cpp`. `boot` is a counter kept in NVS (EEPROM on the ESP8266) and increments on every reset.

## Wi-Fi and MQTT settings

Copy [`src/secrets.example.h`](src/secrets.example.h) to `src/secrets.h` (git-ignored) and fill in the Wi-Fi name/password, the gateway's IP and the MQTT user/password. Use an IP, not `smartflora-gw.local`: the ESP8266 cannot resolve `.local`, so give the Pi a fixed IP on the router.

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
