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
    node-status.schema.json
    node-status.example.json
  <next connection>/              - add a new folder; existing ones stay untouched
```

Rules:
- **Schema** = `<name>.schema.json`, **example** = `<name>.example.json`, in the same folder. An object is one example; an array is several. Every schema must have an example.
- `$id` = `https://smartflora.example/contracts/v1/<folder>/<name>.schema.json`. Reference shared definitions with `"$ref": "../common/common.schema.json#/$defs/<name>"`.

## Connection index

| Folder | Diagram connection | Transport |
|---|---|---|
| [`node-gateway`](node-gateway) | Sensor node → Gateway | MQTT |
| `camera-gateway` | ESP32-CAM → Gateway | HTTP |
| `gateway-cloud` | Gateway ↔ Cloud | HTTP + WebSocket |
| `cloud-ai` | AI ↔ Cloud | HTTP |
| `cloud-dashboard` | Cloud ↔ Dashboard | HTTP + WebSocket |

## node-gateway

Transport is MQTT through Mosquitto on the gateway. Both topics use QoS 1.

| Topic | Retained | Schema | Sent when |
|---|---|---|---|
| `smartflora/v1/{node_id}/telemetry` | no | [`node-telemetry`](node-gateway/node-telemetry.schema.json) | every sampling cycle |
| `smartflora/v1/{node_id}/status` | yes | [`node-status`](node-gateway/node-status.schema.json) | on connect (`online`), and as the Last Will (`offline`) when the node drops |

Sensor values (`readings`):

| Field | Sensor | Unit |
|---|---|---|
| `soil_moisture_pct`, `soil_moisture_raw` | Capacitive Soil Moisture | % / 12-bit ADC |
| `soil_temp_c` | DS18B20 | °C |
| `air_temp_c`, `air_humidity_pct` | DHT22 | °C / % |
| `light_lux` | BH1750 | lx |

## Conventions for every connection

- **Version lives in the topic/URL** (`smartflora/v1/…`, `/v1/…`), not in the payload. Adding a field means changing the schema and every side together; a change that breaks old consumers means `v2`.
- **Closed schemas** (`additionalProperties: false`) to catch typos. Senders must not send fields outside the schema.
- **Time** is RFC 3339 UTC and always ends in `Z`. A device without a synced clock omits `ts` and the gateway stamps the arrival time.
- **A failed sensor reads `null`**, with the sensor and cause listed in `faults`. Never send `0` in its place.
- **Units are part of the field name** (`_pct`, `_c`, `_lux`, `_s`), matching the table in [DESIGN.md §4.1](../docs/design/DESIGN.md).
- **`node_id`** is `node-<12 hex digits of the MAC address>`.
- **A node does not know which greenhouse it is in.** The `node_id` → greenhouse mapping is gateway configuration, so a module can move without reflashing firmware.
- **De-duplication:** the gateway drops repeated messages (for example QoS 1 redelivery) by `(node_id, boot, seq)`. `boot` is a boot counter kept in NVS; `seq` increases by 1 per cycle and restarts at 0 after a boot.
- **A node that dies silently:** `status` is retained and the node registers a Last Will (`{"node_id": …, "state": "offline"}`) when it connects, so the broker announces `offline` for it.
- **Security (MQTT):** set ACLs so a node can publish only to its own `smartflora/v1/<node_id>/#`.
