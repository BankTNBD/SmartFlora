# firmware/node — sensor node (ESP32)

PlatformIO project (Arduino framework). Reads the four real sensors in [`src/sensors.h`](src/sensors.h) every 5 s and publishes telemetry to the gateway's Mosquitto (`smartflora/v1/{node_id}/telemetry`), printing the same JSON line to serial, matching [`node-telemetry.schema.json`](../../contracts/node-gateway/node-telemetry.schema.json). A sensor that fails reads `null` and is listed in `faults`. It also publishes a retained `online` status on connect, with an `offline` Last Will ([`node-status.schema.json`](../../contracts/node-gateway/node-status.schema.json)); the per-sensor `ok` / `fault` / `absent` comes from the latest reads. `boot` is a counter kept in NVS and increments on every reset.

## Wiring

ESP32 DevKit; the pin labels on the board are the GPIO numbers.

| Sensor | Signal | GPIO | Notes |
|---|---|---|---|
| AM2301 (DHT21) | DATA | 27 | 10 kΩ pull-up to 3V3 |
| DS18B20 | DATA | 25 | 4.7 kΩ pull-up to 3V3 |
| BH1750 (GY-302) | SDA / SCL | 21 / 22 | ADDR floating or GND (0x23) |
| Soil moisture, resistive | S | 34 | 3.3 V supply |

All sensors take 3V3 and GND. `soil_moisture_pct` comes from the dry/wet constants in `sensors.h`: 0 (dry) to 1970 (measured in water) for the resistive probe in use. Replace them with the raw values of your own probe (a capacitive one reads higher when dry, so its dry value is the larger). A raw value of 0 is reported as `disconnected`, so a bone-dry resistive probe shows no value rather than 0 %.

## Wi-Fi and MQTT settings

Copy [`src/secrets.example.h`](src/secrets.example.h) to `src/secrets.h` (git-ignored) and fill in the Wi-Fi name/password, the gateway's IP and the MQTT user/password. Use an IP, not `smartflora-gw.local`, so give the Pi a fixed IP on the router.

## Build and flash

The one environment is `node` (`esp32dev`). The serial port is per machine: copy [`platformio.local.ini.example`](platformio.local.ini.example) to `platformio.local.ini` (git-ignored) and set your port (`pio device list`). Without it PlatformIO auto-detects the port.

PlatformIO Core is not on `PATH` by default; use `~/.platformio/penv/bin/pio` or `export PATH="$HOME/.platformio/penv/bin:$PATH"`.

```bash
pio run -e node -t upload    # flash
pio device monitor           # serial at 115200
```
