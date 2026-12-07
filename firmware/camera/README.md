# Pot camera (ESP32-CAM)

One AI-Thinker ESP32-CAM per pot. Every minute it publishes a 240x320 (portrait) JPEG to `smartflora/v1/{camera_id}/image` on the
gateway's Mosquitto; the gateway stores the newest one in Firestore and the dashboard shows it live
(contracts/README.md, "Pot pictures"). `{camera_id}` is the camera's own id, `cam-` + its MAC, so every camera takes the
same build.

**Link it to a pot on the dashboard:** a new camera appears under **Cameras** as having no node linked. Pick the sensor
node it watches there (and change it there later; no reflashing).

```bash
cp src/secrets.example.h src/secrets.h        # Wi-Fi, MQTT host/user/password, OTA_PASSWORD
cp platformio.local.ini.example platformio.local.ini   # your serial port
pio run -t upload && pio device monitor
```

`secrets.h` may list more than one Wi-Fi (`WIFI_MORE_NETWORKS`), and the gateway is found as `smartflora-gw.local`, with
`MQTT_HOST` as the fallback: see [the node's README](../node/README.md#wi-fi-and-mqtt-settings).

Serial shows `picture sent: 240x320, NNNN bytes` each cycle. Use `../cam-test` first to check a new board and its
cable, and to aim the camera (its `/stream` page).

- The sensor captures 320x240 and the firmware turns it 90 degrees clockwise before sending. If the picture comes out
  upside down, set `ROTATE_CLOCKWISE` to `false` in `src/main.cpp`.
- The camera has its own MQTT client id (`cam-` + MAC) and no Last Will; the pot's online/offline stays the node's.
- Change `IMAGE_MS` together with `image_interval_s` in the gateway config: the gateway drops pictures that arrive faster.
- Check on the Pi: `mosquitto_sub -h localhost -u smartflora -P ... -t 'smartflora/v1/+/image' -C 1 | wc -c`

If `loop()` hangs for 30 s (`WATCHDOG_S`), for example inside the camera driver, the task watchdog restarts the board;
serial shows `Task watchdog got triggered`. Losing Wi-Fi or the broker does not restart it.

## Update over Wi-Fi (OTA)

The camera accepts new firmware from a computer on the same network, like the sensor node: password protected, and off
while `OTA_PASSWORD` is empty or missing. `cam` (the default) flashes over USB, `cam_ota` over Wi-Fi.

### Set up once

1. In `src/secrets.h`, set `#define OTA_PASSWORD "..."` (letters, digits, `-` and `_` only; make it long).
2. In `platformio.local.ini`, add the camera's address and the same password:

   ```ini
   [env:cam_ota]
   upload_port = 192.168.1.61    ; or cam-xxxxxxxxxxxx.local
   upload_flags = --auth=the-same-password
   ```

3. Flash **over USB** (`pio run -e cam -t upload`). OTA needs the two app slots of the `min_spiffs.csv` partition table,
   and only a USB flash writes a new table.
4. The serial monitor shows `OTA ready: cam-xxxxxxxxxxxx.local (192.168.x.x)` once Wi-Fi is up. A DHCP reservation on
   the router keeps that IP stable.

### Each update

1. Raise `FW_VERSION` in `src/main.cpp`.
2. Upload (add `--upload-port <address>` to pick another camera):

   ```bash
   pio run -e cam_ota -t upload
   ```

3. Pictures pause while the image transfers, then the camera restarts and sends one about 8 s later. The camera
   publishes no status message, so read the running version from its mDNS record (macOS; stop it with Ctrl-C):

   ```bash
   dns-sd -L cam-xxxxxxxxxxxx _arduino._tcp local
   ```

   The record lists `fw_version=...`.

### Limits and troubleshooting

The limits (no rollback, trusted networks only, `-v` prints the password) and the upload errors are the node's: see
[the node's README](../node/README.md#limits), with `cam_ota` in place of `node_ota`. In addition:

- A camera that resets during an upload usually lacks power: use a steady 5 V supply with short wires.
- The camera driver is shut down during a transfer and started again if the update fails. If `capture failed` keeps
  appearing after a failed update, reset the board.
