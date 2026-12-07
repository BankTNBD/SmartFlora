# gateway — Raspberry Pi 4

Mosquitto broker plus the gateway service. The service reads what the nodes publish
([`contracts/node-gateway`](../contracts/node-gateway)), drops duplicates and malformed messages, queues the rest in a
SQLite outbox, [acknowledges it to the node](#delivery-and-outages) and writes it to Firestore. It also reads the water
tank wired to the Pi (level and TDS) and switches the water pump and fan through a relay board, from the dashboard or by
itself, where an [AI model](#ai-advice-gemini) can advise auto mode. It watches for problems and
[reports them](#alerts-discord-bot) to the dashboard and a Discord channel.

| File | What |
|---|---|
| [`setup-mosquitto.sh`](setup-mosquitto.sh), [`mosquitto/`](mosquitto) | Install the broker with password login, topic ACLs, and optional TLS |
| [`gateway.py`](gateway.py) | The service (MQTT → validate → de-duplicate → outbox → Firestore) |
| [`station.py`](station.py) | Tank sampling, the control loop and what goes up to the dashboard |
| [`control.py`](control.py) | Pump and fan rules (manual and auto) and the safety limits |
| [`hardware.py`](hardware.py) | Ultrasonic sensor, TDS through an ADS1115, relays; or a simulation of them |
| [`cloud.py`](cloud.py) | Firestore listeners for the mode, plant settings and commands |
| [`alerts.py`](alerts.py) | What counts as a problem, the alert history and the Discord bot |
| [`ai.py`](ai.py) | Asks a Gemini decision model what auto mode should do differently |
| [`ai_eval.py`](ai_eval.py) | How often that advice matches a person's labels, and how long an answer takes |
| [`ui.py`](ui.py), [`ui/`](ui), [`settings.py`](settings.py), [`kiosk/`](kiosk) | The [touchscreen page](#touchscreen): web page and API, the settings it may change, and the kiosk that shows it on the Pi's screen |
| [`setup-gateway.sh`](setup-gateway.sh), [`smartflora-gateway.service`](smartflora-gateway.service) | Venv, config skeleton, systemd unit |
| [`config.example.toml`](config.example.toml) | Becomes `/etc/smartflora/gateway.toml` |
| [`test_gateway.py`](test_gateway.py), [`test_station.py`](test_station.py), [`test_alerts.py`](test_alerts.py), [`test_ai.py`](test_ai.py), [`test_ai_eval.py`](test_ai_eval.py), [`test_ui.py`](test_ui.py), [`test_settings.py`](test_settings.py), [`test_cloud.py`](test_cloud.py) | `python -m unittest` (needs `paho-mqtt`; the tests of the Gemini client also need `google-genai`) |

## Delivery and outages

| What is down | Where the data waits | Afterwards |
|---|---|---|
| Wi-Fi, Mosquitto or this service | In each node's RAM buffer (about an hour) | The node resends in order; each sample carries `age_s`, so it keeps its time |
| Internet or Firestore | In the SQLite outbox here, on disk | Uploaded in order; a frame's id is its document id, so a retry cannot duplicate it |

- A node's sample is acknowledged (`smartflora/v1/{node_id}/ack`) only after it is committed to the database. If the
  write fails, no ack goes out and the node sends it again.
- The MQTT session is clean: the broker holds nothing while the service is down, since the nodes do. A node with
  firmware older than 0.5.0 does not resend, so it loses the samples it takes while the service is down: update the
  gateway first, then the nodes straight after.
- Samples older than 15 s are stored but do not drive the pump and fan.
- `telemetry_interval_s` applies to when samples were taken, so a delivered backlog has the same spacing as live data.
- If Firestore refuses a batch as invalid, its frames are written one at a time and only the refused ones are dropped.
- Node status changes (`online` / `offline`) are not acknowledged. After a restart of this service it gets each node's
  last one (retained), not the changes in between.

**Packet delivery rate.** Each answered message is logged in the `received` table of the outbox database for 7 days
(`node_id`, `boot`, `seq`, `age_s`, arrival time `at`, `status`), including the samples that are not uploaded. Per node
and boot, with the path from `outbox_path` in the config (needs `sudo apt-get install sqlite3`):

```bash
sqlite3 -header -column /var/lib/smartflora/outbox.db "SELECT node_id, boot, COUNT(DISTINCT seq) AS delivered, MAX(seq) - MIN(seq) + 1 AS taken, ROUND(100.0 * COUNT(DISTINCT seq) / (MAX(seq) - MIN(seq) + 1), 2) AS pct, SUM(status = 'duplicate') AS resent_after_stored, MAX(age_s) AS max_delay_s FROM received GROUP BY node_id, boot"
```

`seq` counts the node's samples, so a gap is a sample that never arrived. Samples lost before the first or after the
last one in the log are not counted.

## Firestore layout

One gateway is one greenhouse: the gateway is the grouping unit, and every node that publishes to its broker belongs
to it. `gateway_id` is `gw-` plus the 12 hex digits of the Pi's MAC address, set in `gateway.toml`.

| Path | Written by the gateway |
|---|---|
| `gateways/{gateway_id}` | `tank` (latest `ts`, `readings`, `faults`) and `control` (`ts`, `mode`, `pump`, `fan`, `pump_reason` when the pump was forced off, and `ai_advice` when active in `auto` mode). `name`, `layout`, `positions` and `control_config` belong to the dashboard |
| `gateways/{gateway_id}/tank_readings/{frame_id}` | One document per uploaded tank sample, for the history charts |
| `gateways/{gateway_id}/control_history/{frame_id}` | Every change of mode, pump, fan or AI advice (`ts`, `mode`, `pump`, `fan`, `pump_reason`, `ai_advice`) |
| `gateways/{gateway_id}/alerts/{frame_id}` | Every alert (`ts`, `kind`, `state` `raised`/`cleared`, and `node_id`, `metric`, `sensor`, `value`, `limit` where they apply; `watering`, `ventilation` and their confidences for `ai_advice`) |
| `gateways/{gateway_id}/commands/{command_id}` | Written by the dashboard (`actuator`, `state`, `ts`, `ttl_s`); the gateway adds `result` (`ts`, `status`, `error_code`) |
| `gateways/{gateway_id}/nodes/{node_id}` | One document per node (one pot): `latest` (`ts`, `node_id`, `readings`, `faults`; replaced whole each time) and `status` (`state`, `ts`). Its `config` (name, plant, optimal ranges) belongs to the dashboard |
| `gateways/{gateway_id}/cameras/{camera_id}` | A camera's newest picture: `ts`, `jpeg` (bytes, replaced each time; written directly, not through the outbox). Its `node_id`, the pot it watches, belongs to the dashboard |
| `gateways/{gateway_id}/nodes/{node_id}/readings/{frame_id}` | One document per uploaded sample of that node, for the history charts and CSV export |

Each node keeps its own `latest`, so several nodes under one gateway do not overwrite each other. A reader merges them:
the newest non-null value of each field from the nodes that are online and recent.

## Differences from [`contracts/gateway-cloud`](../contracts/gateway-cloud)

The gateway writes Firestore directly with a service account instead of `POST /ingest`. The uplink-frame shape is still
used as the outbox format, and a frame's `id` is its Firestore document id, so retries and replays are idempotent.
There is no WebSocket either. The downlink frames are Firestore documents the gateway listens to
([`cloud.py`](cloud.py)): `config` is `gateways/{gateway_id}.control_config.mode` (the plants and ranges come from the
node documents and `plant_types`), and `command` is a document in `commands`. A command carries `ttl_s` (seconds, at
most 60) instead of `expires_at`, so it expires by the server's clock rather than the browser's.

## Tank, pump and fan

Wiring (BCM numbers, set in `gateway.toml`; power the Pi off first):

| Part | Connect | Notes |
|---|---|---|
| Ultrasonic HC-SR04 / JSN-SR04T | VCC → 5 V, GND, TRIG → GPIO 23, ECHO → GPIO 24 | **ECHO is 5 V**: use a divider (1 kΩ from ECHO to GPIO 24, 2 kΩ from GPIO 24 to GND) |
| ADS1115 | VDD → 3.3 V, GND, SDA → GPIO 2, SCL → GPIO 3, ADDR → GND (0x48) | |
| TDS probe board | VCC → 3.3 V, GND, AOUT → ADS1115 A0 | Set `water_temp_c` and calibrate `tds_factor` with a known solution |
| Relay board | IN1 (pump) → GPIO 17, IN2 (fan) → GPIO 27, VCC, GND | Most boards are `active_low`. Power the pump and fan from their own supply through the relays, never from the Pi |

Measure the tank and set `empty_distance_cm` (sensor to the bottom) and `full_distance_cm` (sensor to full water). The
level sensor needs at least 2 cm of air above a full tank.

**A 5 V relay board may never switch off.** On some boards the Pi's 3.3 V "high" is not high enough: the relay is on
from the moment the service takes the pin and only drops when it lets go (service stopped), even though the dashboard
says "off". Test before connecting the pump. Use a board with a `JD-VCC` jumper (remove it, then `JD-VCC` → 5 V and
`VCC` → 3.3 V), a board rated for 3.3 V inputs, a 74HCT125 level shifter between the pin and the input, or an NPN
transistor that pulls the input low (this one needs `active_low = false`).

**Control** ([`control.py`](control.py)):

- **Manual** (the default until the dashboard says otherwise): the dashboard switches the pump and fan. A command that
  arrives after its `ttl_s` is rejected as `expired`, so a stale "pump on" cannot fire after a reconnect.
- **Auto:** the pump waters when the average soil moisture of the online pots is below their average lower bound + 5, in
  pulses of `pump_pulse_s` with `pump_rest_s` between them. The fan runs when the average air temperature is above the
  upper bound − 1 or the humidity above the upper bound − 3, with hysteresis. It keeps working without internet, using
  the last mode and plant settings it received.
- **Emergency stop and float switch** (wired to a node, [`firmware/node`](../firmware/node/README.md#emergency-stop-and-float-switch-interrupts)):
  the relays switch as soon as the node's message arrives. While any node reports the stop, pump and fan are off, commands
  to switch them on are rejected as `emergency_stop` and auto mode waits. While any node reports low water, the pump is
  off. On release, manual mode leaves everything off; auto mode carries on at once and may start the pump again.
  The state is kept across restarts of this service and still counts if the node goes silent. If a node that last said
  stop or low water is taken out for good, clear its retained message (with the broker's user and password). Deleting the pot
  on the dashboard does not do this:

  ```bash
  mosquitto_pub -h localhost -u smartflora -P 'MQTT_PASSWORD' -t 'smartflora/v1/NODE_ID/safety' -r -n
  ```

- **Safety, in both modes:** the pump never runs below `min_water_level_pct` or when the level is unknown, and never
  longer than `pump_max_on_s`. Everything is switched off when the mode changes, when the service starts or stops, and if
  the control loop fails.

These are software limits. If the Pi loses power or crashes hard, what the relays do depends on the board and wiring:
use normally-open contacts so the pump and fan stay off without a signal. The node's switches also act through this
software, over Wi-Fi: where a flood or an injury would matter, add a switch in the pump's own power supply.

**Without the hardware:** set `driver = "simulate"` under `[hardware]` (made-up tank readings, relays that only exist in
memory). Remove the `[hardware]` section to run the gateway without any of this.

**Against the Firebase emulator** (no service account key needed): start the emulators (see
[`dashboard/web/README.md`](../dashboard/web/README.md)), then run
`FIRESTORE_EMULATOR_HOST=127.0.0.1:8080 python gateway.py my-config.toml` with `driver = "simulate"`.

## Alerts (Discord bot)

Every 5 s [`alerts.py`](alerts.py) checks what the gateway holds. A problem that lasts `hold_s` (60 s) is reported once,
and once more when it has been gone as long. Each report goes to the dashboard's alert history and, if configured, to a
Discord channel.

| Alert | When |
|---|---|
| Pot offline | Its node said goodbye (Last Will), or has sent nothing for 2 minutes |
| Pot too low / high | A metric in `metrics` (soil moisture and air temperature by default) is outside the pot's optimal range. Needs `[hardware]`, which is what reads the pots' settings from the cloud |
| Sensor failed | A pot or tank sensor reads `null` |
| Tank low | Water level under `low_water_pct` (20 %) |
| Water quality | TDS above `tds_max_ppm` (1500) or under `tds_min_ppm` (off) |
| Pump stopped | It reached `pump_max_on_s` (reported at once) |
| Emergency stop | Pressed and released, each reported at once and every time |
| Gateway started | The service started, e.g. after a power cut |

The same problem is not reported again within `repeat_s` (30 min); one that comes back sooner is reported if it is still
there when that time has passed. Archived pots are ignored. Without internet, Discord messages wait in the outbox
database (up to 50, for a day) and are sent in order afterwards.

**Set up the bot** (once):

1. [discord.com/developers/applications](https://discord.com/developers/applications) → *New Application* → *Bot* →
   *Reset Token*, and copy the token. It lets anyone act as the bot: keep it only in `gateway.toml`, never in git or chat.
2. *OAuth2* → *URL Generator*: scope `bot`, permissions *View Channels* and *Send Messages*. Open the generated URL and
   add the bot to your server.
3. In Discord turn on *Settings → Advanced → Developer Mode*, right-click the channel → *Copy Channel ID*. For a private
   channel, also add the bot to it.
4. Add to `/etc/smartflora/gateway.toml`:

   ```toml
   [discord]
   bot_token = "..."
   channel_id = "..."
   ```

5. Send a test message from the `gateway` folder, then restart the service:

   ```bash
   .venv/bin/python alerts.py /etc/smartflora/gateway.toml
   ```

   ```bash
   sudo systemctl restart smartflora-gateway
   ```

The thresholds are in the `[alerts]` section of [`config.example.toml`](config.example.toml). The bot only posts; it does
not read messages or take commands.

## Touchscreen

With `[ui]` in the config ([`ui.py`](ui.py)) the gateway serves a page for a touchscreen on the Pi, and
[`kiosk/`](kiosk/README.md) shows it full screen from boot on Raspberry Pi OS Lite. It reads the same objects as the
control loop, so it works without internet.

| Tab | |
|---|---|
| Overview | Tank level and TDS with a one-hour chart, the mode (auto / manual), pump and fan switches, why the pump stopped, the AI's advice |
| Pots | Each pot's readings, shaded when outside its optimal range, and whether it is online |
| Alerts | Open problems and the recent events |
| System | Address, uptime, MQTT, frames waiting for upload, time of the last upload |
| Settings | Locked by a PIN. The values below, changed with + and − buttons |

- **Switching** goes through the controller like a command from the dashboard: the emergency stop, low water and the
  longest run apply, and manual mode is needed. A mode chosen on the screen is also written to Firestore
  (`control_config.mode`), so the dashboard follows; the gateway only takes the dashboard's mode when that changes.
- **Settings** are saved to `overrides.json` next to `gateway.toml` and lie over it after a restart (the page offers
  *Restart now*; the service stops, the pump and fan go off, and systemd starts it again). `gateway.toml` is never
  rewritten. Only the fields in [`settings.py`](settings.py) can be changed, each within limits: the tank distances,
  water temperature and TDS factor, the minimum water level, the pump's longest run, pulse and rest, the alert
  thresholds, the upload and retention intervals, and the AI interval and confidence. The pins, the hardware driver,
  `require_water_level` and every password and token cannot be changed there. A damaged `overrides.json` is ignored.
- **The PIN** (4 to 8 digits) is stored hashed in `ui.json` next to the config:
  `.venv/bin/python ui.py set-pin /etc/smartflora/gateway.toml`. Without one the settings stay locked. Five wrong
  tries lock the login for a minute, and a login ends after five idle minutes.
- **Network.** The page listens on `127.0.0.1` only. Another `host` in `[ui]` opens it to the network, where it asks for
  the PIN for everything and refuses to start without one (use 6 digits or more there); the page is plain HTTP, so use that on a trusted network only
  and list the names it may be reached by in `allowed_hosts`. Requests with another `Host` or `Origin` are refused, and
  the page sends a strict content-security-policy.

## AI advice (Gemini)

In auto mode [`ai.py`](ai.py) asks a Gemini decision model ([Decisions API](https://aistudio.google.com/docs/decisions-api),
`gemini-decision-1`) every `interval_s` (30 min): given the last hour of readings, each pot's plant and optimal ranges, the
tank level and how long the pump and fan ran, should the greenhouse be watered, and ventilated, **less**, **the same** or
**more** than usual? The answers move the switching points of auto mode:

| Switching point | less | same (normal) | more |
|---|---|---|---|
| Pump on when soil moisture is below | lower bound | lower bound + 5 | lower bound + 10, at most the middle of the range |
| Fan on when temperature is above | upper bound | upper bound − 1 | upper bound − 3 |
| Fan on when air humidity is above | upper bound | upper bound − 3 | upper bound − 8 |

- The model never switches a relay. The tank minimum, the longest pump run and the rest between pulses apply as always.
- An answer with a confidence below `min_confidence` (0.6) counts as "same". Advice lasts two intervals: if the internet
  or the model is gone, auto mode returns to its normal rules by itself.
- Every question, answer, latency and switching point is appended to `/var/lib/smartflora/ai_decisions.jsonl`. A change of
  advice is also reported like an alert: dashboard history and Discord.
- Sent to Google: sensor values, plant types and ranges, no names. On the API's free tier Google may use what is sent to
  improve its products.

**Set up** (once):

1. Create an API key at [aistudio.google.com/api-keys](https://aistudio.google.com/api-keys).
2. On the Pi, save it as one line `GEMINI_API_KEY=...` in `/etc/smartflora/ai.env` (never in git or chat):

   ```bash
   install -m 600 /dev/null /etc/smartflora/ai.env && nano /etc/smartflora/ai.env
   ```

3. Add to `/etc/smartflora/gateway.toml`:

   ```toml
   [ai]
   interval_s = 1800   # 120 for a demonstration
   ```

4. From the `gateway` folder: install the library and the new service file, then check the key with made-up readings:

   ```bash
   ./setup-gateway.sh
   ```

   ```bash
   set -a && . /etc/smartflora/ai.env && set +a && .venv/bin/python ai.py
   ```

5. `sudo systemctl restart smartflora-gateway`; the log says `AI advice: gemini-decision-1 every 1800 s`. The dashboard
   must be in auto mode. The first question comes 2 minutes after the start.

To try the loop without sensors or relays, set `driver = "simulate"` under `[hardware]`.

**How good is the advice:** [`ai_eval.py`](ai_eval.py) compares it with labels a person gave to the same readings
([steps, in Thai](../docs/results/README.md#ความแม่นและเวลาตอบของคำแนะนำ-ai)).

## Setup on the Pi

1. Mosquitto: `./setup-mosquitto.sh` (once). This configures password auth and topic ACLs (`/etc/mosquitto/acl`, scoping users under `smartflora/v1/...`).
   - To also enable TLS on port `8883` (generating a self-signed CA + broker certificate in `/etc/mosquitto/certs`): run `./setup-mosquitto.sh --tls`, and uncomment `port`, `tls`, `ca_cert` under `[mqtt]` in `/etc/smartflora/gateway.toml`.
   - Keep port `1883` active until your ESP32 node/camera firmware uses `espMqttClientSecure` with `ca.crt`; once all devices use TLS, disable plaintext port `1883` with `./setup-mosquitto.sh --tls-only`. The node and camera firmware in this repository do not use TLS yet, so they stay on port `1883`.
   - The script makes one user per run (it asks for the password). The gateway uses `smartflora`; for a production
     greenhouse also create the two restricted users of the ACL and put them in each device's `secrets.h` (`MQTT_USER`,
     `MQTT_PASSWORD`), then update the devices (over Wi-Fi if OTA is set up). A node or camera that keeps `smartflora`
     still works, but a stolen device could then read and write every topic:

     ```bash
     ./setup-mosquitto.sh smartflora-node
     ./setup-mosquitto.sh smartflora-cam
     ```
2. Firebase service account key (Firebase console → Project settings → Service accounts → Generate new private key).
   Copy it to `/etc/smartflora/firebase-key.json` with mode 600. It grants full access to the project: never commit it.
   Also deploy [`cloud/firestore.indexes.json`](../cloud/firestore.indexes.json) (`firebase deploy --only firestore`) so Firestore deletes expired history documents (`expire_at`, default `retention_days = 90`).
3. Wire the tank sensors and relays (above) and copy `contracts/` to the Pi next to `gateway/` (`~/contracts`): the service reads the accepted readings fields and ranges from `contracts/common/common.schema.json`, so a new sensor type needs no gateway change. Then `./setup-gateway.sh`, then edit `/etc/smartflora/gateway.toml`: the MQTT password, the tank dimensions and the pins (`gateway_id` is filled in from the Pi's MAC; check it). Log out and in once so the new `gpio`/`i2c` group membership applies

4. `sudo systemctl start smartflora-gateway`, then `journalctl -u smartflora-gateway -f`.

At the default 30 s upload interval each node costs about 5,800 Firestore writes a day (the free quota is 20,000). A pot camera adds 1,440 a day at the default `image_interval_s = 60`, and the tank another 5,800 (its pump and fan changes are few).
