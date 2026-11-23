# gateway — Raspberry Pi 4

Mosquitto broker plus the gateway service. The service reads what the nodes publish
([`contracts/node-gateway`](../contracts/node-gateway)), drops duplicates and malformed messages, queues the rest in a
SQLite outbox and writes it to Firestore.

| File | What |
|---|---|
| [`setup-mosquitto.sh`](setup-mosquitto.sh), [`mosquitto/`](mosquitto) | Install the broker with password login |
| [`gateway.py`](gateway.py) | The service (MQTT → validate → de-duplicate → outbox → Firestore) |
| [`setup-gateway.sh`](setup-gateway.sh), [`smartflora-gateway.service`](smartflora-gateway.service) | Venv, config skeleton, systemd unit |
| [`config.example.toml`](config.example.toml) | Becomes `/etc/smartflora/gateway.toml` |
| [`test_gateway.py`](test_gateway.py) | `python -m unittest` (needs `paho-mqtt`) |

## Firestore layout

One gateway is one greenhouse: the gateway is the grouping unit, and every node that publishes to its broker belongs
to it. `gateway_id` is `gw-` plus the 12 hex digits of the Pi's MAC address, set in `gateway.toml`.

| Path | Written by the gateway |
|---|---|
| `gateways/{gateway_id}` | Created empty once; its `name` and `layout` belong to the dashboard |
| `gateways/{gateway_id}/nodes/{node_id}` | One document per node (one pot): `latest` (`ts`, `node_id`, `readings`, `faults`; replaced whole each time) and `status` (`state`, `ts`). Its `config` (name, plant, optimal ranges) belongs to the dashboard |
| `gateways/{gateway_id}/nodes/{node_id}/camera/latest` | The pot's newest picture from its ESP32-CAM: `ts`, `node_id`, `jpeg` (bytes, replaced each time; written directly, not through the outbox) |
| `gateways/{gateway_id}/nodes/{node_id}/readings/{frame_id}` | One document per uploaded sample of that node, for the history charts and CSV export |

Each node keeps its own `latest`, so several nodes under one gateway do not overwrite each other. A reader merges them:
the newest non-null value of each field from the nodes that are online and recent.

## Differences from [`contracts/gateway-cloud`](../contracts/gateway-cloud)

The gateway writes Firestore directly with a service account instead of `POST /ingest`. The uplink-frame shape is still
used as the outbox format, and a frame's `id` is its Firestore document id, so retries and replays are idempotent.
Downlink (WebSocket commands and config) and the `control_state` / `result` frames are not implemented yet.

## Setup on the Pi

1. Mosquitto: `./setup-mosquitto.sh` (once).
2. Firebase service account key (Firebase console → Project settings → Service accounts → Generate new private key).
   Copy it to `/etc/smartflora/firebase-key.json` with mode 600. It grants full access to the project: never commit it.
3. Copy `contracts/` to the Pi next to `gateway/` (`~/contracts`): the service reads the accepted readings fields and ranges from `contracts/common/common.schema.json`, so a new sensor type needs no gateway change. Then `./setup-gateway.sh`, then edit `/etc/smartflora/gateway.toml`: the MQTT password (`gateway_id` is filled in from the Pi's MAC; check it)

4. `sudo systemctl start smartflora-gateway`, then `journalctl -u smartflora-gateway -f`.

At the default 30 s upload interval each node costs about 5,800 Firestore writes a day (the free quota is 20,000). A pot camera adds 1,440 a day at the default `image_interval_s = 60`.
