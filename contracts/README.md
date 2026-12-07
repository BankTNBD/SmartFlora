# contracts — message schemas (JSON)

## Layout

One folder per connection, named `<source>-<destination>` after the arrow in the diagram. Anything shared lives in `common/`.

```
contracts/
  README.md                       - index (this file)
  common/
    common.schema.json            - definitions shared by several connections (not a message)
  node-gateway/                   - Sensor node → Gateway (MQTT)
    node-telemetry.schema.json
    node-telemetry.example.json
    node-ack.schema.json
    node-ack.example.json
    node-status.schema.json
    node-status.example.json
    node-safety.schema.json
    node-safety.example.json
  gateway-cloud/                  - Gateway ↔ Cloud (HTTP + WebSocket)
    uplink-frame.{schema,example}.json
    downlink-frame.{schema,example}.json
    ingest-request.{schema,example}.json
    ingest-response.{schema,example}.json
  <next connection>/              - add a new folder; existing ones stay untouched
```

Rules:
- **Schema** = `<name>.schema.json`, **example** = `<name>.example.json`, in the same folder. An object is one example; an array is several. Every schema must have an example.
- `$id` = `https://smartflora.example/contracts/v1/<folder>/<name>.schema.json`. Reference shared definitions with `"$ref": "../common/common.schema.json#/$defs/<name>"`, and a schema in the same folder with `"$ref": "<name>.schema.json"`.
- A definition moves into `common/` as soon as two schemas use it.

## Connection index

| Folder | Diagram connection | Transport |
|---|---|---|
| [`node-gateway`](node-gateway) | Sensor node → Gateway | MQTT |
| `camera-gateway` | ESP32-CAM → Gateway | MQTT |
| [`gateway-cloud`](gateway-cloud) | Gateway ↔ Cloud | HTTP + WebSocket |
| `cloud-ai` | AI ↔ Cloud | HTTP |
| `cloud-dashboard` | Cloud ↔ Dashboard | HTTP + WebSocket |

## node-gateway

Transport is MQTT through Mosquitto on the gateway. These topics use QoS 1.

| Topic | Retained | Schema | Sent when |
|---|---|---|---|
| `smartflora/v1/{node_id}/telemetry` | no | [`node-telemetry`](node-gateway/node-telemetry.schema.json) | every sampling cycle, and again until acknowledged |
| `smartflora/v1/{node_id}/ack` (gateway → node) | no | [`node-ack`](node-gateway/node-ack.schema.json) | the gateway is done with a sample |
| `smartflora/v1/{node_id}/status` | yes | [`node-status`](node-gateway/node-status.schema.json) | on connect (`online`), and as the Last Will (`offline`) when the node drops |
| `smartflora/v1/{node_id}/safety` | yes | [`node-safety`](node-gateway/node-safety.schema.json) | the emergency stop or float switch changed, and on connect |

**Delivery of telemetry.** The MQTT acknowledgement (PUBACK) only says that the broker has the message, which it also says while the gateway service is down. So the gateway answers each sample itself, after storing it:

1. The node keeps every sample in a buffer in RAM and sends the oldest one, with `age_s`.
2. The gateway validates it, commits it to its database and publishes the `ack` (`accepted`, `duplicate` or `rejected`).
3. The node drops the sample and sends the next one. Without an `ack` it sends the same sample again, with a new `age_s`, after 5 s, then 10, 20 and every 30 s.

One sample is in flight at a time, so samples arrive in order, which the de-duplication relies on. The gateway uses a clean MQTT session: the broker holds nothing for it while it is down, because a held copy would carry an out-of-date `age_s`. The node keeps the data instead, and likewise discards the MQTT client's own unsent copies before it reconnects.

**Pot pictures.** Each pot may have an ESP32-CAM of its own. It is a separate device and publishes under its own id, `cam-` + its MAC (12 hex digits). Which pot it watches is chosen on the dashboard, where a new camera is listed as not linked to a node; the gateway does not need to know.

| Topic | Retained | QoS | Payload | Sent when |
|---|---|---|---|---|
| `smartflora/v1/{camera_id}/image` | no | 0 | one JPEG (binary, at most 600,000 bytes; QVGA turned to 240x320 portrait, about 10-20 KB) | every minute or so |

There is no JSON schema: the gateway checks the JPEG start/end markers and the size, drops anything else, and keeps at most one picture per camera per `image_interval_s`. Pictures skip the outbox (only the newest is of use) and are stored as `gateways/{gateway_id}/cameras/{camera_id}`: `ts` and `jpeg` (bytes) written by the gateway, and `node_id`, the pot it watches, written by the dashboard (absent while it is not linked; one camera per pot).

Sensor values (`readings`):

| Field | Sensor | Unit |
|---|---|---|
| `soil_moisture_pct`, `soil_moisture_raw` | Resistive soil moisture probe | % / 12-bit ADC |
| `soil_temp_c` | DS18B20 | °C |
| `air_temp_c`, `air_humidity_pct` | AM2301 (DHT21) | °C / % |
| `light_lux` | BH1750 | lx |

Sensors wired to the gateway (`tankReadings`, sent as `tank_telemetry` frames, not over MQTT):

| Field | Sensor | Unit |
|---|---|---|
| `water_level_pct` | derived from the ultrasonic distance and the tank dimensions | % |
| `water_distance_cm` | Ultrasonic (HC-SR04 / JSN-SR04T) | cm |
| `water_tds_ppm` | TDS probe via ADS1115 | ppm |

## gateway-cloud

Two channels, each with one job. The gateway is the only side that opens connections (it sits behind a home/farm router), and both use `Authorization: Bearer <gateway token>`. `gateway_id` is `gw-<12 hex digits of the MAC address>`.

| Channel | Direction | Carries | Schema |
|---|---|---|---|
| `POST /v1/gateways/{gateway_id}/ingest` | gateway → cloud | batches of uplink frames, acknowledged one by one | [`ingest-request`](gateway-cloud/ingest-request.schema.json) → [`ingest-response`](gateway-cloud/ingest-response.schema.json) |
| `wss://…/v1/gateways/{gateway_id}/ws` | cloud → gateway | live commands and config, one JSON frame per message | [`downlink-frame`](gateway-cloud/downlink-frame.schema.json) |

Everything the gateway says goes up through HTTP (one reliable path); the WebSocket exists so the cloud can push to the gateway without polling. Both directions use the same envelope: `{ id, type, ts, payload }`.

**Uplink frames** ([`uplink-frame`](gateway-cloud/uplink-frame.schema.json)):

| `type` | Meaning |
|---|---|
| `telemetry` | One node sample. `boot`, `seq` and `uptime_s` are not forwarded. |
| `tank_telemetry` | Tank water level and TDS, from the sensors wired to the gateway. |
| `node_status` | A node went `online` / `offline`. |
| `control_state` | Mode, pump, fan, and active `ai_advice` (when in `auto` mode) of this gateway. Latest `ts` wins; every one is also kept as history. |
| `alert` | A problem began or ended, the emergency stop was pressed or released (`emergency_stop`), the gateway started, or the AI advice changed (`ai_advice`). The gateway posts the same events to Discord itself. |
| `result` | Answer to a downlink frame: `applied`, or `rejected` with an `error_code`. |

**Downlink frames** ([`downlink-frame`](gateway-cloud/downlink-frame.schema.json)):

| `type` | Meaning |
|---|---|
| `command` | Switch the pump or fan. Manual mode only. Carries `expires_at` and is never replayed. |
| `config` | This gateway's plant and mode. Sent each time the WebSocket connects. |

How it behaves:
- **Store and forward.** The gateway writes every uplink frame to a persistent outbox with a fresh `id`, then sends from it. A frame leaves the outbox when the response says `accepted`, `duplicate` or `rejected`. Anything else (timeout, 5xx, 429) means resend the same batch with the same ids.
- **Idempotent.** The cloud keys on `id`, so retries and replays after a gateway restart are harmless.
- **Commands are live, config is state.** A `command` that arrives after `expires_at` is rejected as `expired`, so a stale "pump on" cannot fire after a reconnect. A `config` is safe to repeat, which is how a gateway that was offline catches up.
- **A command with no `result` by its `expires_at` counts as timed out** on the cloud side.
- **Unknown frame types** are answered `rejected / unsupported_type`. New types (camera images) are added to `uplink-frame` when their connections are designed, which means deploying the cloud before the gateway.
- **Errors are keys, not text.** `error_code` is translated by the UI ([DESIGN.md §6](../docs/design/DESIGN.md)).
- **Firestore transport.** The gateway currently talks to Firestore directly instead of HTTP and WebSocket; [`gateway/README.md`](../gateway/README.md) says which document stands for which frame.


## Conventions for every connection

- **Version lives in the topic/URL** (`smartflora/v1/…`, `/v1/…`), not in the payload. Adding a field means changing the schema and every side together; a change that breaks old consumers means `v2`.
- **Closed schemas** (`additionalProperties: false`) to catch typos. Senders must not send fields outside the schema.
- **Time** is RFC 3339 UTC and always ends in `Z`. A device without a synced clock omits `ts` and the gateway stamps the arrival time (for node telemetry, minus `age_s`).
- **A missing key means the sensor is not installed; `null` means it failed.** A node reports only the sensors it has (at least one) in `readings`. A failed sensor reads `null`, with the sensor and cause listed in `faults`. Never send `0` in its place. Consumers must treat every key as optional. `common.schema.json` `readings` is the single registry of fields and valid ranges.
- **Units are part of the field name** (`_pct`, `_c`, `_lux`, `_s`), matching the table in [DESIGN.md §4.1](../docs/design/DESIGN.md).
- **`node_id`** is `node-<12 hex digits of the MAC address>`.
- **A gateway is the grouping unit.** One gateway is one greenhouse (a group of nodes, one plant, one pump and fan). A node does not know which gateway it belongs to: it belongs to whichever gateway's broker it publishes to, so moving a module means pointing it at another broker. `gateway_id` (`gw-<12 hex digits of the MAC address>`) identifies the group in URLs and in the cloud.
- **De-duplication:** the gateway drops repeated messages (for example QoS 1 redelivery) by `(node_id, boot, seq)`. `boot` is a boot counter kept in NVS; `seq` increases by 1 per cycle and restarts at 0 after a boot. A repeat is answered with `ack` `duplicate`.
- **A pot deleted on the dashboard:** the gateway publishes an empty retained `status` for that node, so the broker no longer repeats its last one. `safety` is left as it is.
- **A node that dies silently:** `status` is retained and the node registers a Last Will (`{"node_id": …, "state": "offline"}`) when it connects, so the broker announces `offline` for it.
- **Security (MQTT):** set ACLs so a node can publish and subscribe only under its own `smartflora/v1/<node_id>/#`.
