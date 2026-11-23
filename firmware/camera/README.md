# Pot camera (ESP32-CAM)

One AI-Thinker ESP32-CAM per pot. Every minute it publishes a 320x240 JPEG to `smartflora/v1/{node_id}/image` on the
gateway's Mosquitto; the gateway stores the newest one under that pot in Firestore and the dashboard shows it live
(contracts/README.md, "Pot pictures"). `{node_id}` is the id of the pot's **sensor node**, not of the camera.

```bash
cp src/secrets.example.h src/secrets.h        # Wi-Fi, MQTT host/user/password, POT_NODE_ID
cp platformio.local.ini.example platformio.local.ini   # your serial port
pio run -t upload && pio device monitor
```

Serial shows `picture sent: 320x240, NNNN bytes` each cycle. Use `../cam-test` first to check a new board and its
cable, and to aim the camera (its `/stream` page).

- The camera has its own MQTT client id (`cam-` + MAC) and no Last Will; the pot's online/offline stays the node's.
- Change `IMAGE_MS` together with `image_interval_s` in the gateway config: the gateway drops pictures that arrive faster.
- Check on the Pi: `mosquitto_sub -h localhost -u smartflora -P ... -t 'smartflora/v1/+/image' -C 1 | wc -c`
