# firmware/node — sensor node (ESP32 / ESP8266)

PlatformIO project (Arduino framework). Reads the four real sensors in [`src/sensors.h`](src/sensors.h) every 5 s and publishes telemetry to the gateway's Mosquitto (`smartflora/v1/{node_id}/telemetry`), printing the same JSON line to serial, matching [`node-telemetry.schema.json`](../../contracts/node-gateway/node-telemetry.schema.json). A sensor that fails reads `null` and is listed in `faults`. It also publishes a retained `online` status on connect, with an `offline` Last Will ([`node-status.schema.json`](../../contracts/node-gateway/node-status.schema.json)); the per-sensor `ok` / `fault` / `absent` comes from the latest reads. `boot` is a counter kept in NVS (EEPROM on the ESP8266) and increments on every reset.

## Wiring

| Sensor | Signal | ESP8266 NodeMCU (header / GPIO) | ESP32 DevKit (GPIO) | Notes |
|---|---|---|---|---|
| AM2301 (DHT21) | DATA | D5 / 14 | 27 | 10 kΩ pull-up to 3V3 |
| DS18B20 | DATA | D6 / 12 | 25 | 4.7 kΩ pull-up to 3V3 |
| BH1750 (GY-302) | SDA / SCL | D2 / 4, D1 / 5 | 21 / 22 | ADDR floating or GND (0x23) |
| Capacitive soil moisture | AOUT | A0 | 34 | 3.3 V supply |

All sensors take 3V3 and GND. Do not use S0-S3 (SD0-SD3, flash pins), and avoid D0 (GPIO16, no 1-Wire/I2C) and D3/D4/D8 (boot pins) for these sensors. `soil_moisture_pct` uses placeholder dry/wet constants in `sensors.h`: replace them with the raw values read in dry air and in water.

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
