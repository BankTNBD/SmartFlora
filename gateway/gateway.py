"""SmartFlora gateway service.

MQTT (node -> gateway, contracts/node-gateway) -> validate -> de-duplicate -> persistent outbox -> Firestore.
Each telemetry message is answered with an ack once its sample is in the outbox's database; the node keeps the sample
and sends it again until then.
A node's emergency stop and float switch (…/safety) reach the pump and fan the moment they arrive.
With a [hardware] section in the config it also runs the greenhouse station (station.py): the tank sensors and the pump
and fan relays wired to the Pi, controlled from the dashboard.
It watches for problems and reports them to the dashboard and a Discord channel (alerts.py), and with [ai] in the
config an AI model advises the station's auto mode (ai.py).
The outbox holds uplink frames in the contracts/gateway-cloud/uplink-frame shape. A frame leaves it only after
Firestore accepted the write, and each frame's id is its Firestore document id, so retries are idempotent.
"""
import json
import logging
import os
import re
import signal
import sqlite3
import sys
import threading
import time
import tomllib
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import paho.mqtt.client as mqtt

import settings

log = logging.getLogger("gateway")

NODE_ID = re.compile(r"^node-[0-9a-f]{12}$")
CAMERA_ID = re.compile(r"^cam-[0-9a-f]{12}$")
GATEWAY_ID = re.compile(r"^gw-[0-9a-f]{12}$")
# The repo layout is kept on the Pi (~/gateway next to ~/contracts), so the contract is read from there.
COMMON_SCHEMA = Path(__file__).resolve().parent.parent / "contracts" / "common" / "common.schema.json"
BATCH = 100  # frames per Firestore batch (2 writes each, limit 500)
MAX_IMAGE = 600_000  # bytes; a Firestore document is limited to 1 MiB
MAX_AGE_S = 7 * 24 * 3600  # the largest age_s of the contract
STALE_SAMPLE_S = 15  # an older sample is history: it is stored, but the control loop does not act on it
RECEIVED_DAYS = 7  # how long the delivery log is kept
DEFAULT_RETENTION_DAYS = 90  # Firestore TTL for history collections (0 disables expire_at)


class Invalid(Exception):
    pass


class Spec:
    """Accepted readings fields, ranges and fault values, read from contracts/common/common.schema.json."""

    def __init__(self, path=COMMON_SCHEMA):
        with open(path) as f:
            defs = json.load(f)["$defs"]
        self.readings = {}  # field -> (min, max, integer?)
        for field, p in defs["readings"]["properties"].items():
            types = p["type"] if isinstance(p["type"], list) else [p["type"]]
            self.readings[field] = (p["minimum"], p["maximum"], "number" not in types)
        self.fault_sensors = set(defs["fault"]["properties"]["sensor"]["enum"])
        self.fault_codes = set(defs["fault"]["properties"]["code"]["enum"])


def _is_int(v):
    return isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2**63  # SQLite's integer range


def _is_whole(v):
    return isinstance(v, int) and not isinstance(v, bool)


def _is_num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def parse_ts(s):
    if not isinstance(s, str) or not s.endswith("Z"):
        raise Invalid("ts must be RFC 3339 UTC")
    try:
        return datetime.fromisoformat(s)
    except ValueError as e:
        raise Invalid("bad ts") from e


def iso(dt):
    return dt.astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def validate_telemetry(msg, node_id, spec):
    if not isinstance(msg, dict) or msg.get("node_id") != node_id:
        raise Invalid("node_id does not match topic")
    if not _is_int(msg.get("boot")) or not _is_int(msg.get("seq")):
        raise Invalid("boot/seq must be non-negative integers")
    readings = msg.get("readings")
    # A missing key means the sensor is not installed, so only unknown keys and bad values are errors.
    if not isinstance(readings, dict) or not readings or set(readings) - set(spec.readings):
        raise Invalid("bad readings")
    for key, v in readings.items():
        lo, hi, integer = spec.readings[key]
        if v is not None and not ((_is_whole(v) if integer else _is_num(v)) and lo <= v <= hi):
            raise Invalid(f"{key} out of range")
    faults = msg.get("faults")
    if not isinstance(faults, list) or not all(
        isinstance(f, dict) and f.get("sensor") in spec.fault_sensors and f.get("code") in spec.fault_codes for f in faults
    ):
        raise Invalid("bad faults")
    if "ts" in msg:
        parse_ts(msg["ts"])
    if "age_s" in msg and not (_is_int(msg["age_s"]) and msg["age_s"] <= MAX_AGE_S):
        raise Invalid("bad age_s")


def validate_status(msg, node_id):
    if not isinstance(msg, dict) or msg.get("node_id") != node_id:
        raise Invalid("node_id does not match topic")
    if msg.get("state") not in ("online", "offline"):
        raise Invalid("bad state")


def validate_safety(msg, node_id):
    if not isinstance(msg, dict) or msg.get("node_id") != node_id:
        raise Invalid("bad safety message")
    if set(msg) != {"node_id", "estop", "water_low"} or not all(isinstance(msg[k], bool) for k in ("estop", "water_low")):
        raise Invalid("bad safety message")


class Outbox:
    """SQLite store-and-forward queue, the last (boot, seq) seen per node and the delivery log, committed together."""

    def __init__(self, path):
        self.db = sqlite3.connect(path, check_same_thread=False)
        self.lock = threading.Lock()
        self.last_upload = None  # epoch seconds of the last successful upload, for the touchscreen
        with self.lock, self.db:
            self.db.execute("CREATE TABLE IF NOT EXISTS outbox (n INTEGER PRIMARY KEY AUTOINCREMENT, frame TEXT NOT NULL)")
            self.db.execute("CREATE TABLE IF NOT EXISTS seen (node_id TEXT PRIMARY KEY, boot INTEGER, seq INTEGER)")
            self.db.execute("CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
            # One row per telemetry message answered, to measure the packet delivery rate (README).
            self.db.execute(
                "CREATE TABLE IF NOT EXISTS received "
                "(node_id TEXT, boot INTEGER, seq INTEGER, age_s INTEGER, at TEXT, status TEXT)"
            )
            oldest = iso(datetime.now(timezone.utc) - timedelta(days=RECEIVED_DAYS))
            self.db.execute("DELETE FROM received WHERE at < ?", (oldest,))

    def pending(self):
        """How many frames wait for upload."""
        with self.lock:
            return self.db.execute("SELECT COUNT(*) FROM outbox").fetchone()[0]

    def save(self, key, value):
        """Keep a setting (any JSON value) across restarts."""
        with self.lock, self.db:
            self.db.execute("INSERT OR REPLACE INTO settings VALUES (?, ?)", (key, json.dumps(value)))

    def load(self, key):
        with self.lock:
            row = self.db.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
        return None if row is None else json.loads(row[0])

    def is_new(self, node_id, boot, seq):
        with self.lock:
            row = self.db.execute("SELECT boot, seq FROM seen WHERE node_id = ?", (node_id,)).fetchone()
        return row is None or (boot, seq) > tuple(row)

    def add(self, frame, seen=None, received=None):
        """Queue a frame (or None), record seen = (node_id, boot, seq) and log received =
        (node_id, boot, seq, age_s, at, status), all in one transaction."""
        with self.lock, self.db:
            if frame is not None:
                self.db.execute("INSERT INTO outbox (frame) VALUES (?)", (json.dumps(frame),))
            if seen is not None:
                self.db.execute("INSERT OR REPLACE INTO seen VALUES (?, ?, ?)", seen)
            if received is not None:
                self.db.execute("INSERT INTO received VALUES (?, ?, ?, ?, ?, ?)", received)

    def batch(self, limit=BATCH):
        with self.lock:
            rows = self.db.execute("SELECT n, frame FROM outbox ORDER BY n LIMIT ?", (limit,)).fetchall()
        return [n for n, _ in rows], [json.loads(f) for _, f in rows]

    def delete(self, ns):
        with self.lock, self.db:
            self.db.executemany("DELETE FROM outbox WHERE n = ?", [(n,) for n in ns])


class Gateway:
    def __init__(self, outbox, interval_s, spec=None, image_interval_s=60, publish=None):
        self.spec = spec or Spec()
        self.outbox = outbox
        self.publish = publish  # publish(topic, payload, retain=False), for the telemetry acks and forget()
        self.interval_s = interval_s
        self.image_interval_s = image_interval_s
        self.last_kept = {}  # node_id -> monotonic sample time of the last telemetry frame queued
        self.last_image = {}  # camera_id -> monotonic time of the last image kept
        self.images = {}  # camera_id -> (ts, jpeg): the newest image not yet uploaded; images skip the outbox
        self.images_lock = threading.Lock()
        self.latest = {}  # node_id -> (monotonic sample time, readings): every fresh sample, for the control loop
        self.offline = set()  # nodes whose last status was "offline"
        # node_id -> {"estop", "water_low"}. Kept across restarts: a stop must hold before the broker is back.
        self.safety = outbox.load("safety") or {}
        self.on_safety = None  # called when that changes, on the MQTT thread
        self.nodes_lock = threading.Lock()
        self.now = lambda: datetime.now(timezone.utc)
        self.mono = time.monotonic

    def handle(self, topic, raw):
        """One MQTT message. Never raises: a bad message is logged and dropped."""
        try:
            _, version, node_id, kind = topic.split("/")
            # Pictures come from a camera under its own id, everything else from a sensor node.
            if version != "v1" or not (CAMERA_ID if kind == "image" else NODE_ID).match(node_id):
                raise Invalid("unexpected topic")
            if kind == "image":  # binary JPEG, not JSON
                self._image(raw, node_id)
                return
            if kind == "status" and not raw:  # forget() clearing the retained status, coming back to us
                return
            if kind == "safety" and not raw:  # the retained state was cleared: the node is gone for good
                self._safety(None, node_id)
                return
            msg = json.loads(raw)
            if kind == "telemetry":
                self._telemetry(msg, node_id)
            elif kind == "status":
                self._status(msg, node_id)
            elif kind == "safety":
                validate_safety(msg, node_id)
                self._safety({k: msg[k] for k in ("estop", "water_low")}, node_id)
        except (Invalid, ValueError) as e:  # ValueError covers bad JSON and the topic unpack
            log.warning("dropped %s: %s", topic, e)
        except sqlite3.Error:  # no ack goes out, so the node sends a sample again
            log.exception("could not store %s", topic)

    def _image(self, raw, camera_id):
        """A pot camera (ESP32-CAM). Which pot it watches is chosen on the dashboard and is of no concern here. Only the
        newest image is of use, so images are not queued: one waits in memory for the uploader and is replaced by the
        next, and a lost one is simply dropped."""
        if not (4 <= len(raw) <= MAX_IMAGE) or raw[:2] != b"\xff\xd8" or raw[-2:] != b"\xff\xd9":
            raise Invalid(f"not a JPEG of at most {MAX_IMAGE} bytes ({len(raw)} bytes)")
        now = self.mono()
        last = self.last_image.get(camera_id)
        if last is not None and now - last < self.image_interval_s:
            return
        self.last_image[camera_id] = now
        with self.images_lock:
            self.images[camera_id] = (self.now(), bytes(raw))

    def take_images(self):
        """The images waiting for upload as [(camera_id, ts, jpeg)], emptying the queue."""
        with self.images_lock:
            items, self.images = self.images, {}
        return [(c, ts, jpeg) for c, (ts, jpeg) in items.items()]

    def node_readings(self):
        """Copies of (latest readings per node, offline nodes), for the control loop on another thread."""
        with self.nodes_lock:
            return dict(self.latest), set(self.offline)

    def forget(self, node_id):
        """The pot was deleted on the dashboard. The broker's retained status is cleared, or the next restart would
        bring the pot back as an offline one. Its safety state is left alone: a web page must not release a stop."""
        if not NODE_ID.match(node_id):
            return
        with self.nodes_lock:
            self.latest.pop(node_id, None)
            self.offline.discard(node_id)
        self.last_kept.pop(node_id, None)  # should the node come back, its first sample is uploaded at once
        if self.publish:
            self.publish(f"smartflora/v1/{node_id}/status", "", retain=True)

    def node_safety(self):
        """(emergency stop, low water) as the nodes report them: true while any node says so, also one that has
        gone silent since."""
        with self.nodes_lock:
            return (any(s["estop"] for s in self.safety.values()), any(s["water_low"] for s in self.safety.values()))

    def _safety(self, state, node_id):
        with self.nodes_lock:
            if self.safety.get(node_id) == state:
                return
            if state is None:
                del self.safety[node_id]
            else:
                self.safety[node_id] = state
            kept = dict(self.safety)
        log.warning("%s: %s", node_id, "safety state cleared" if state is None else
                    f"emergency stop {'ON' if state['estop'] else 'off'}, float switch {'LOW' if state['water_low'] else 'ok'}")
        try:
            if self.on_safety:
                self.on_safety()  # first: the relays matter more than the record
        finally:
            self.outbox.save("safety", kept)

    def _frame(self, type_, ts, payload):
        return {"id": str(uuid.uuid4()), "type": type_, "ts": iso(ts), "payload": payload}

    def _telemetry(self, msg, node_id):
        mono, now = self.mono(), self.now()
        try:
            validate_telemetry(msg, node_id, self.spec)
        except Invalid:
            # Sending it again would not help, so the node is told to let go of it.
            if isinstance(msg, dict) and _is_int(msg.get("boot")) and _is_int(msg.get("seq")):
                age_s = msg.get("age_s", 0)
                key = (node_id, msg["boot"], msg["seq"])
                self.outbox.add(None, received=(*key, age_s if _is_int(age_s) else None, iso(now), "rejected"))
                self._ack(*key, "rejected")
            raise
        key = (node_id, msg["boot"], msg["seq"])
        age_s = msg.get("age_s", 0)
        if not self.outbox.is_new(*key):  # sent again because the ack was lost or late
            self.outbox.add(None, received=(*key, age_s, iso(now), "duplicate"))
            self._ack(*key, "duplicate")
            return
        sampled = mono - age_s
        if age_s <= STALE_SAMPLE_S:
            with self.nodes_lock:
                self.latest[node_id] = (sampled, msg["readings"])
                self.offline.discard(node_id)
        # Throttled by when the samples were taken, so a backlog delivered in seconds keeps its history.
        last = self.last_kept.get(node_id)
        frame = None  # a throttled sample still counts as seen, but is not uploaded
        if last is None or sampled - last >= self.interval_s:
            ts = parse_ts(msg["ts"]) if "ts" in msg else now - timedelta(seconds=age_s)
            payload = {"node_id": node_id, "readings": msg["readings"], "faults": msg["faults"]}
            frame = self._frame("telemetry", ts, payload)
        self.outbox.add(frame, seen=key, received=(*key, age_s, iso(now), "accepted"))
        if frame is not None:
            self.last_kept[node_id] = sampled  # only once stored: a resend after a failed write must not be throttled
        self._ack(*key, "accepted")

    def _ack(self, node_id, boot, seq, status):
        if self.publish:
            payload = {"node_id": node_id, "boot": boot, "seq": seq, "status": status}
            self.publish(f"smartflora/v1/{node_id}/ack", json.dumps(payload))

    def _status(self, msg, node_id):
        validate_status(msg, node_id)
        with self.nodes_lock:
            self.offline.add(node_id) if msg["state"] == "offline" else self.offline.discard(node_id)
        payload = {"node_id": node_id, "state": msg["state"]}
        self.outbox.add(self._frame("node_status", self.now(), payload))


class PermanentError(Exception):
    """Firestore will never accept this batch; retrying is pointless."""


class FirestoreSink:
    """Writes frames as gateways/{gateway_id}/nodes/{node_id} (latest + status) and its history
    gateways/{gateway_id}/nodes/{node_id}/readings/{frame_id}.

    The station's frames go to gateways/{gateway_id} (`tank`, `control`), its history to .../tank_readings/{frame_id}
    and a command's `result` to .../commands/{command_id}. Every control state is also kept in .../control_history and
    every alert in .../alerts.

    A gateway is the grouping unit (one greenhouse) and a node is one pot. The gateway only ever writes `latest` and
    `status` on a node document, `ts` and `jpeg` on a camera document and `tank` and `control` on its own, which it
    otherwise creates empty: `name`, `layout`, `positions`, `control_config`, `config` (plant, ranges) and a camera's
    `node_id` belong to the dashboard and are never touched here.
    """

    def __init__(self, gateway_id, key_file=None, db=None, project_id=None, retention_days=DEFAULT_RETENTION_DAYS):
        if db is None:
            from google.cloud import firestore

            if os.environ.get("FIRESTORE_EMULATOR_HOST"):  # local testing: no key needed
                from google.auth.credentials import AnonymousCredentials

                db = firestore.Client(project=project_id or "demo-smartflora", credentials=AnonymousCredentials())
            else:
                db = firestore.Client.from_service_account_json(key_file)
        self.db = db
        self.gateway = db.collection("gateways").document(gateway_id)
        self.retention_days = max(0, int(retention_days))
        self.created = False  # the empty gateway document is written once

    def _history(self, ts, data):
        return {**data, "expire_at": ts + timedelta(days=self.retention_days)} if self.retention_days > 0 else data

    def write(self, frames):
        from google.api_core.exceptions import InvalidArgument

        batch = self.db.batch()
        if not self.created:
            batch.set(self.gateway, {}, merge=True)
        for f in frames:
            p = f["payload"]
            ts = parse_ts(f["ts"])
            if f["type"] == "tank_telemetry":
                data = {"ts": ts, "readings": p["readings"], "faults": p["faults"]}
                batch.set(self.gateway.collection("tank_readings").document(f["id"]), self._history(ts, data))
                batch.set(self.gateway, {"tank": data}, merge=["tank"])
                continue
            if f["type"] == "control_state":
                state = {"ts": ts, **p}
                batch.set(self.gateway.collection("control_history").document(f["id"]), self._history(ts, state))
                batch.set(self.gateway, {"control": state}, merge=["control"])
                continue
            if f["type"] == "mode":
                # The mode chosen on the touchscreen; the dashboard owns this field otherwise.
                batch.set(self.gateway, {"control_config": {"mode": p["mode"]}}, merge=["control_config.mode"])
                continue
            if f["type"] == "alert":
                batch.set(self.gateway.collection("alerts").document(f["id"]), self._history(ts, {"ts": ts, **p}))
                continue
            if f["type"] == "result":
                result = {"ts": ts, **{k: v for k, v in p.items() if k != "ref"}}
                batch.set(self.gateway.collection("commands").document(p["ref"]), {"result": result}, merge=["result"])
                continue
            node = self.gateway.collection("nodes").document(p["node_id"])
            if f["type"] == "telemetry":
                data = {"ts": ts, "node_id": p["node_id"], "readings": p["readings"], "faults": p["faults"]}
                batch.set(node.collection("readings").document(f["id"]), self._history(ts, data))
                # A field-path merge replaces `latest` as a whole; a plain merge would keep readings of a
                # sensor that has since disappeared from the node's samples.
                batch.set(node, {"latest": data}, merge=["latest"])
            elif f["type"] == "node_status":
                batch.set(node, {"status": {"state": p["state"], "ts": ts}}, merge=["status"])
        try:
            batch.commit()
        except InvalidArgument as e:
            raise PermanentError(str(e)) from e
        self.created = True

    def write_image(self, camera_id, ts, jpeg):
        """A camera's newest picture, gateways/{gateway_id}/cameras/{camera_id}. The document's `node_id` (the pot it
        watches) belongs to the dashboard, so only the picture and its time are replaced."""
        camera = self.gateway.collection("cameras").document(camera_id)
        camera.set({"ts": ts, "jpeg": jpeg}, merge=["ts", "jpeg"])


def write_each(outbox, sink, ns, frames):
    """Frame by frame, so that one frame Firestore rejects does not take the rest of its batch with it."""
    for n, frame in zip(ns, frames):
        try:
            sink.write([frame])
        except PermanentError:
            log.exception("dropping frame %s, which Firestore rejects", frame["id"])
        outbox.delete([n])


def upload_forever(outbox, sink, stop):
    delay = 1
    while not stop.is_set():
        ns, frames = outbox.batch()
        if not frames:
            stop.wait(1)
            continue
        try:
            try:
                sink.write(frames)
                outbox.delete(ns)
            except PermanentError:
                write_each(outbox, sink, ns, frames)
            outbox.last_upload = time.time()
        except Exception:
            log.exception("upload failed; retrying in %ds", delay)
            stop.wait(delay)
            delay = min(delay * 2, 60)
            continue
        delay = 1


def flush(outbox, sink):
    """One last attempt to upload what is queued, e.g. "pump off" when the service stops. Failures are left queued."""
    ns, frames = outbox.batch()
    if not frames:
        return
    try:
        sink.write(frames)
    except Exception:
        log.exception("could not upload the last %d frames; they stay queued", len(frames))
        return
    outbox.delete(ns)
    outbox.last_upload = time.time()


def image_forever(gateway, sink, stop):
    """Upload the newest camera images. A failed upload is dropped: the next picture replaces it anyway."""
    while not stop.wait(1):
        for camera_id, ts, jpeg in gateway.take_images():
            try:
                sink.write_image(camera_id, ts, jpeg)
            except Exception:
                log.exception("image upload for %s failed; dropped", camera_id)


def configure_mqtt(client, mqtt_cfg):
    """Apply credentials and optional TLS settings, returning (host, port)."""
    client.username_pw_set(mqtt_cfg["user"], mqtt_cfg["password"])
    tls = bool(mqtt_cfg.get("tls") or mqtt_cfg.get("ca_cert"))
    if tls:
        client.tls_set(ca_certs=mqtt_cfg.get("ca_cert") or None)
        if mqtt_cfg.get("tls_insecure"):
            client.tls_insecure_set(True)
    return mqtt_cfg["host"], mqtt_cfg.get("port", 8883 if tls else 1883)


def main(config_path):
    import ai
    import alerts
    import ui

    with open(config_path, "rb") as f:
        base_cfg = tomllib.load(f)
    # What the touchscreen saved lies over the TOML (settings.py); without a screen there is no such file.
    cfg = settings.apply(base_cfg, settings.load_overrides(settings.overrides_path(config_path), base_cfg))
    gateway_id = cfg.get("gateway_id", "")
    if not GATEWAY_ID.match(gateway_id):
        sys.exit('gateway_id in the config must look like "gw-" plus the 12 hex digits of this Pi\'s MAC address')

    outbox = Outbox(cfg["outbox_path"])
    up = cfg["upload"]
    gateway = Gateway(outbox, up["telemetry_interval_s"], image_interval_s=up.get("image_interval_s", 60))
    firebase = cfg.get("firebase", {})
    sink = FirestoreSink(gateway_id, key_file=firebase.get("key_file"), project_id=firebase.get("project_id"),
                         retention_days=up.get("retention_days", DEFAULT_RETENTION_DAYS))
    station = None
    if "hardware" in cfg:
        import cloud
        import hardware
        from control import Controller
        from station import Station

        sensors, relays = hardware.build(cfg)
        station = Station(gateway, Controller(relays, cfg.get("control")), sensors, cfg["tank"], up["telemetry_interval_s"])
        gateway.on_safety = station.apply_safety
    # Clean session: Mosquitto holds nothing while the gateway is down. The nodes keep what was not acknowledged and send
    # it again with an age_s that is still right, which a copy held by the broker would not have.
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2, client_id="smartflora-gateway", clean_session=True)
    gateway.publish = lambda topic, payload, retain=False: client.publish(topic, payload, qos=1, retain=retain)
    host, port = configure_mqtt(client, cfg["mqtt"])
    client.reconnect_delay_set(1, 30)

    def on_connect(c, userdata, flags, reason_code, properties):
        log.info("MQTT connected: %s", reason_code)
        if not reason_code.is_failure:
            c.subscribe([(f"smartflora/v1/+/{kind}", qos)
                         for kind, qos in (("safety", 1), ("telemetry", 1), ("status", 1), ("image", 0))])

    client.on_connect = on_connect
    client.on_message = lambda c, u, msg: gateway.handle(msg.topic, msg.payload)
    client.connect_async(host, port)
    client.loop_start()

    stop = threading.Event()
    threading.Thread(target=image_forever, args=(gateway, sink, stop), daemon=True).start()
    alerter = alerts.build(cfg, gateway, station)
    threading.Thread(target=alerter.run, args=(stop,), daemon=True).start()
    advisor = ai.build(cfg, gateway, station, alerter.post)
    if advisor:
        threading.Thread(target=advisor.run, args=(stop,), daemon=True).start()
    # The touchscreen's page. "Restart" on it stops the service the way SIGTERM does; systemd starts it again.
    touchscreen = ui.build(cfg, base_cfg, config_path, gateway, station, alerter, stop.set, client.is_connected)
    if touchscreen:
        threading.Thread(target=touchscreen.run, args=(stop,), daemon=True).start()
    signal.signal(signal.SIGTERM, lambda *_: stop.set())
    signal.signal(signal.SIGINT, lambda *_: stop.set())
    watches = []
    try:
        if station:
            threading.Thread(target=station.run, args=(stop,), daemon=True).start()
            watches = cloud.watch(sink, station)
        upload_forever(outbox, sink, stop)
    finally:
        stop.set()
        for w in watches:
            w.unsubscribe()
        if station:
            station.close()  # pump and fan off
            flush(outbox, sink)
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    main(sys.argv[1] if len(sys.argv) > 1 else "/etc/smartflora/gateway.toml")
