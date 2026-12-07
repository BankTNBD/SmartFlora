# firmware/node — sensor node (ESP32)

PlatformIO project (Arduino framework). Reads the four real sensors in [`src/sensors.h`](src/sensors.h) every 5 s on a [task of their own](#tasks-freertos) and publishes telemetry to the gateway's Mosquitto (`smartflora/v1/{node_id}/telemetry`), [keeping each sample until the gateway acknowledges it](#delivery-ack-retry-store-and-forward) and printing it to serial, matching [`node-telemetry.schema.json`](../../contracts/node-gateway/node-telemetry.schema.json). A sensor that fails reads `null` and is listed in `faults`. An [emergency stop button and a float switch](#emergency-stop-and-float-switch-interrupts) are read by interrupt. It also publishes a retained `online` status on connect, with an `offline` Last Will ([`node-status.schema.json`](../../contracts/node-gateway/node-status.schema.json)); the per-sensor `ok` / `fault` / `absent` comes from the latest reads. `boot` is a counter kept in NVS and increments on every reset.

## Tasks (FreeRTOS)

| Task | Core / priority | Stack | Work |
|---|---|---|---|
| `safety` ([`safety.h`](src/safety.h)) | 1 / 4 | 4096 B | Blocked until a switch interrupt wakes it; debounces, applies the rules, drives the LED, saves to NVS and publishes the safety state |
| `sampler` ([`sampler.h`](src/sampler.h)) | 1 / 3 | 4096 B | Reads the sensors every `CYCLE_MS`; sleeps during the DS18B20 conversion |
| `loopTask` (Arduino `loop()`) | 1 / 1 | 8192 B | OTA, MQTT reconnect, the telemetry backlog: builds, sends and resends |
| `mqttclient` (espMqttClient) | 1 / 2 | 5120 B | Network I/O; on connect subscribes to the acks and publishes the `online` status; queues each ack for `loop()` |

The sampler puts each sample in a one-slot queue (`xQueueOverwrite`); the other two tasks read it with `xQueuePeek`, which needs no lock of its own. A second queue (`acks`) carries the gateway's acks from the MQTT task to `loop()`, so only `loop()` touches the backlog. A mutex (`sensorLock`) guards the sensors: the sampler holds it for each read, and `loop()` takes it when an OTA transfer starts, so the update waits for a read under way and no new one starts until it fails or the node restarts. The first MQTT connect waits for the first sample, so the `online` status never reports sensors that have not been read yet. Do not call `mqtt.loop()`: the library task already runs it. Serial prints `sampler: N bytes of stack never used` when that low-water mark drops.

## Delivery (ack, retry, store and forward)

Every sample goes into a ring buffer in RAM ([`delivery.h`](src/delivery.h)) of 720 samples (`BACKLOG`), one hour at one sample per 5 s. `loop()` sends the oldest one, with `age_s` (how old it is, as the node has no clock), and removes it when the gateway's ack arrives on `smartflora/v1/{node_id}/ack`; the protocol is in [`contracts`](../../contracts/README.md#node-gateway). Without an ack it sends the sample again after 5, 10, 20 and then every 30 s, and at once after a reconnect. So samples taken while Wi-Fi, the broker or the gateway service is down arrive afterwards, in order and with their own times.

- When the buffer is full the oldest sample is dropped. While anything is waiting, serial prints `backlog: N samples not acknowledged, M lost to a full buffer` with each new sample (a passing 2 only means an ack was still on its way).
- The buffer is in RAM: a restart (power loss, watchdog, a finished OTA update) loses what was not yet delivered.
- A node needs a gateway that sends acks: update the gateway first, then the nodes. Against an older gateway the node keeps resending its first sample, and none of its later data gets through.

## Emergency stop and float switch (interrupts)

Nothing polls these two pins. An edge runs the interrupt handler (`onEdge()` in [`safety.h`](src/safety.h), in IRAM),
which only notes the time and wakes the `safety` task with `xTaskNotifyFromISR`; the task does the rest (deferred
processing). It sleeps again until the next edge or until a hold time runs out. The rules are in
[`safety_logic.h`](src/safety_logic.h):

- **Emergency stop:** one press latches it (the DevKit's LED lights) and letting go changes nothing. To release it,
  press again and hold for 3 s. The latch is kept in NVS, so a restart does not release it.
- **Float switch:** low water counts at once; water counts as back after 5 s without a low reading.
- Each change, and each MQTT connect, publishes a retained [`node-safety`](../../contracts/node-gateway/node-safety.schema.json)
  message. The gateway then [switches the relays off](../../gateway/README.md#tank-pump-and-fan).

Serial prints `safety: task running N us after the interrupt` for each edge, the time from the interrupt to the task.

**Limit:** the pump and fan are wired to the Pi, so a stop travels over Wi-Fi and MQTT. While Wi-Fi, the broker or the
gateway service is down, a press lights the LED but cannot reach the relays; it arrives on reconnect, and the pump is
still limited to `pump_max_on_s`. For a stop that must always work, also put a switch in the pump and fan power supply.

## Watchdog

If `loop()` or the sampler task stalls for 30 s (`WATCHDOG_S`; for `loop()` up to one sampling cycle longer), the task watchdog restarts the node, and the next status reports `reset_reason` `watchdog`. An OTA transfer feeds it as data arrives. A node that merely cannot reach Wi-Fi or the broker is not restarted.

## Wiring

ESP32 DevKit; the pin labels on the board are the GPIO numbers.

| Sensor | Signal | GPIO | Notes |
|---|---|---|---|
| AM2301 (DHT21) | DATA | 27 | 10 kΩ pull-up to 3V3 |
| DS18B20 | DATA | 25 | 4.7 kΩ pull-up to 3V3 |
| BH1750 (GY-302) | SDA / SCL | 21 / 22 | ADDR floating or GND (0x23) |
| Soil moisture, resistive | S | 34 | 3.3 V supply |
| Emergency stop: push button, normally open | between the pin and GND | 32 | internal pull-up, no resistor needed |
| Float switch, closed when the water is low (optional) | between the pin and GND | 33 | internal pull-up; unconnected reads as water ok. If yours closes when there **is** water, turn the float over |
| LED on the DevKit | emergency stop latched | 2 | on the board, nothing to wire |

All sensors take 3V3 and GND (the two switches only GND). `soil_moisture_pct` comes from the dry/wet constants in `sensors.h`: 0 (dry) to 2680 (saturated, drained soil) for the resistive probe in use. Replace them with the raw values of your own probe (a capacitive one reads higher when dry, so its dry value is the larger). A raw value of 0 is reported as `disconnected`, so a bone-dry resistive probe shows no value rather than 0 %.

## Wi-Fi and MQTT settings

Copy [`src/secrets.example.h`](src/secrets.example.h) to `src/secrets.h` (git-ignored) and fill in the Wi-Fi name/password, the gateway's IP and the MQTT user/password. To update over Wi-Fi, also set `OTA_PASSWORD` (see below).

**Moving between networks** ([`src/net.h`](src/net.h), the camera has the same file):

- `WIFI_MORE_NETWORKS` adds networks. A dropped one is tried again first, then each in turn, 15 s each.
- Before every MQTT connect the node asks for `smartflora-gw.local` (mDNS; `MQTT_HOSTNAME` changes the name) and uses `MQTT_HOST` only if nothing answers. So the Pi's address may differ from one network to the next.
- It cannot work on a network that keeps its clients apart (guest and many public or campus networks), and sign-in with a user name (WPA2-Enterprise) or a web page is not supported.
- mDNS is not authenticated and MQTT is not encrypted here: on an untrusted network another device could pose as the gateway and read the MQTT password. Use your own networks, and the restricted user `smartflora-node`.

## Build and flash

Both environments build the same firmware for `esp32dev`: `node` (the default) flashes over USB, `node_ota` over Wi-Fi. The serial port is per machine: copy [`platformio.local.ini.example`](platformio.local.ini.example) to `platformio.local.ini` (git-ignored) and set your port (`pio device list`). Without it PlatformIO auto-detects the port.

PlatformIO Core is not on `PATH` by default; use `~/.platformio/penv/bin/pio` or `export PATH="$HOME/.platformio/penv/bin:$PATH"`.

```bash
pio run -e node -t upload    # flash
pio device monitor           # serial at 115200
```

The buffer logic and the safety rules have tests that run on the computer:

```bash
c++ -std=c++17 -Wall -Wextra -o /tmp/delivery_test test_host/delivery_test.cpp && /tmp/delivery_test
```

```bash
c++ -std=c++17 -Wall -Wextra -o /tmp/safety_test test_host/safety_test.cpp && /tmp/safety_test
```

## Update over Wi-Fi (OTA)

The node accepts new firmware from a computer on the same network (ArduinoOTA, UDP port 3232), protected by a password. With an empty or missing `OTA_PASSWORD` it does not listen at all.

### Set up once

1. In `src/secrets.h`, set `#define OTA_PASSWORD "..."` (letters, digits, `-` and `_` only; make it long).
2. In `platformio.local.ini`, add the node's address and the same password:

   ```ini
   [env:node_ota]
   upload_port = 192.168.1.60    ; or node-xxxxxxxxxxxx.local
   upload_flags = --auth=the-same-password
   ```

3. Flash **over USB** (`pio run -e node -t upload`). A node whose firmware has no OTA cannot receive it over the air.
4. The serial monitor shows `OTA ready: node-xxxxxxxxxxxx.local (192.168.x.x)` once Wi-Fi is up. A DHCP reservation on the router keeps that IP stable.

### Each update

1. Raise `FW_VERSION` in `src/main.cpp`.
2. Upload (add `--upload-port <address>` to pick another node):

   ```bash
   pio run -e node_ota -t upload
   ```

3. Sampling and telemetry pause while the image transfers, then the node restarts (samples still waiting for an ack are lost). Confirm that its status reports the new `fw_version` (and `reset_reason` `software`), on the Pi:

   ```bash
   mosquitto_sub -h localhost -u smartflora -P '<mqtt password>' -t 'smartflora/v1/+/status' -v
   ```

To change the password, put the new one in `src/secrets.h` and upload while `--auth` still holds the old one, then update `--auth`.

### Limits

- There is no automatic rollback. A build that crashes, or cannot join Wi-Fi (wrong `secrets.h`), has to be replaced over USB. `node_ota` refuses to build with an empty `OTA_PASSWORD`, but it cannot check the other settings.
- The password is checked with an MD5 challenge and the image is neither encrypted nor signed. Use OTA on a trusted network only, and do not expose port 3232 to the internet.
- `ota_quiet.py` keeps the password out of the normal upload log. Verbose mode (`-v`) still prints it.

### Troubleshooting

| Upload shows | Cause and fix |
|---|---|
| `Please specify IP address or host name`, or `Host /dev/cu... Not Found` | `[env:node_ota]` with `upload_port` is missing from `platformio.local.ini` |
| `Host node-....local Not Found` | The `.local` name does not resolve: use the IP |
| `No response from the ESP` | Wrong address; node off or on another network (guest Wi-Fi, client isolation); `OTA_PASSWORD` empty in the running firmware (serial shows `OTA off`); firmware without OTA (flash over USB) |
| `Authentication Failed` | `--auth` differs from the `OTA_PASSWORD` of the firmware **now running** on the node |
| `No response from device` after `Authenticating...OK` | The node connects back to the computer on a random TCP port: allow incoming connections for Python in the firewall, or add `--host_port=45000` on a second line of `upload_flags` and open that port |
| `Error Uploading`; serial shows `OTA: failed (error N)` | Usually weak Wi-Fi: move closer to the access point and retry. N: 1 begin (image too big), 2 connect back, 3 receive, 4 verify. The old firmware keeps running |

On macOS, also check that the app running the command is allowed under System Settings > Privacy & Security > Local Network.
