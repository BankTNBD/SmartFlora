import json
import os
import sqlite3
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone

import gateway as gw

NODE = "node-a4cf12b07e10"
GW = "gw-b827eb123456"
TOPIC = f"smartflora/v1/{NODE}/telemetry"
STATUS_TOPIC = f"smartflora/v1/{NODE}/status"
SAFETY_TOPIC = f"smartflora/v1/{NODE}/safety"


def switches(estop=False, water_low=False, node=NODE):
    return json.dumps({"node_id": node, "estop": estop, "water_low": water_low})


def telemetry(boot=1, seq=0, **over):
    msg = {
        "node_id": NODE, "boot": boot, "seq": seq, "uptime_s": 5,
        "readings": {"soil_moisture_pct": 40, "soil_moisture_raw": 2000, "soil_temp_c": 24.5,
                     "air_temp_c": 27.5, "air_humidity_pct": 60, "light_lux": 15000},
        "faults": [],
    }
    msg.update(over)
    return json.dumps(msg)


class Base(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "outbox.db"))
        self.g = gw.Gateway(self.outbox, interval_s=30)
        self.clock = 0.0
        self.g.mono = lambda: self.clock
        self.g.now = lambda: datetime(2026, 11, 19, 12, 0, 0, tzinfo=timezone.utc)
        self.acks = []
        self.g.publish = lambda topic, payload: self.acks.append((topic, json.loads(payload)))

    def tearDown(self):
        self.dir.cleanup()

    def queued(self):
        return self.outbox.batch()[1]


class SafetyMessageTest(Base):
    def test_any_node_can_stop_and_each_releases_only_its_own(self):
        other = "node-bbbbbbbbbbbb"
        told = []
        self.g.on_safety = lambda: told.append(self.g.node_safety())
        self.assertEqual(self.g.node_safety(), (False, False))
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        self.g.handle(f"smartflora/v1/{other}/safety", switches(water_low=True, node=other))
        self.g.handle(SAFETY_TOPIC, switches(estop=True))  # the retained copy again: nothing new
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "offline"}))  # gone, still stopped
        self.assertEqual(self.g.node_safety(), (True, True))
        self.g.handle(SAFETY_TOPIC, switches())
        self.assertEqual(told, [(True, False), (True, True), (False, True)])
        self.assertEqual(self.queued()[1:], [])  # nothing but the node status goes up from here

    def test_survives_a_restart_and_an_empty_message_clears_it(self):
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        again = gw.Gateway(self.outbox, interval_s=30)
        self.assertEqual(again.node_safety(), (True, False))
        again.handle(SAFETY_TOPIC, b"")
        self.assertEqual(gw.Gateway(self.outbox, interval_s=30).node_safety(), (False, False))

    def test_bad_messages_change_nothing(self):
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        for bad in ("{", "[]", json.dumps({"node_id": NODE, "estop": 0, "water_low": False}),
                    json.dumps({"node_id": NODE, "estop": False}), switches(node="node-bbbbbbbbbbbb")):
            with self.assertLogs("gateway", "WARNING"):
                self.g.handle(SAFETY_TOPIC, bad)
        self.assertEqual(self.g.node_safety(), (True, False))


class GatewayTest(Base):

    def test_telemetry_becomes_uplink_frame(self):
        self.g.handle(TOPIC, telemetry())
        (frame,) = self.queued()
        self.assertEqual(frame["type"], "telemetry")
        self.assertEqual(frame["ts"], "2026-11-19T12:00:00.000Z")  # node sent no ts: arrival time
        self.assertEqual(frame["payload"]["node_id"], NODE)
        self.assertNotIn("boot", frame["payload"])

    def test_redelivery_is_dropped(self):
        self.g.handle(TOPIC, telemetry(seq=0))
        self.clock = 100
        self.g.handle(TOPIC, telemetry(seq=0))
        self.assertEqual(len(self.queued()), 1)

    def test_dedup_survives_restart(self):
        self.g.handle(TOPIC, telemetry(seq=0))
        g2 = gw.Gateway(self.outbox, interval_s=30)
        g2.handle(TOPIC, telemetry(seq=0))
        self.assertEqual(len(self.queued()), 1)

    def test_new_boot_restarts_seq(self):
        self.g.handle(TOPIC, telemetry(boot=1, seq=50))
        self.clock = 100
        self.g.handle(TOPIC, telemetry(boot=2, seq=0))
        self.assertEqual(len(self.queued()), 2)

    def test_throttle_uploads_one_sample_per_interval(self):
        for seq in range(8):
            self.clock = seq * 5.0
            self.g.handle(TOPIC, telemetry(seq=seq))
        self.assertEqual(len(self.queued()), 2)  # t=0 and t=30
        self.assertFalse(self.outbox.is_new(NODE, 1, 3))  # throttled samples still count as seen

    def test_node_ts_is_kept(self):
        self.g.handle(TOPIC, telemetry(ts="2026-11-19T11:59:00Z"))
        self.assertEqual(self.queued()[0]["ts"], "2026-11-19T11:59:00.000Z")

    def test_status_becomes_node_status_frame(self):
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "offline"}))
        (frame,) = self.queued()
        self.assertEqual(frame["type"], "node_status")
        self.assertEqual(frame["payload"], {"node_id": NODE, "state": "offline"})

    def test_invalid_messages_are_dropped(self):
        bad = [
            b"not json",
            b"[]",
            telemetry(node_id="node-000000000000"),  # does not match topic
            telemetry(boot=-1),
            telemetry(seq=True),
            telemetry(faults=[{"sensor": "x", "code": "crc_error"}]),
            telemetry(readings={"soil_moisture_pct": 140, "soil_temp_c": 1, "air_temp_c": 1,
                                "air_humidity_pct": 1, "light_lux": 1}),
            telemetry(readings={}),  # a node with no sensors has nothing to report
            telemetry(readings={"soil_moisture_pct": 40, "co2_ppm": 400}),  # not in the registry
            telemetry(readings={"soil_moisture_raw": 12.5}),  # raw count must be an integer
            telemetry(ts="2026-11-19 12:00:00"),
        ]
        for raw in bad:
            self.g.handle(TOPIC, raw)
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "sleeping"}))
        self.g.handle("smartflora/v2/" + NODE + "/telemetry", telemetry())
        self.assertEqual(self.queued(), [])

    def test_node_with_only_some_sensors_is_accepted(self):
        self.g.handle(TOPIC, telemetry(readings={"soil_moisture_pct": 40, "soil_moisture_raw": 2000}))
        (frame,) = self.queued()
        self.assertEqual(frame["payload"]["readings"], {"soil_moisture_pct": 40, "soil_moisture_raw": 2000})

    def test_null_reading_for_faulted_sensor_is_accepted(self):
        readings = {"soil_moisture_pct": 40, "soil_temp_c": None, "air_temp_c": 1, "air_humidity_pct": 1, "light_lux": 1}
        self.g.handle(TOPIC, telemetry(readings=readings, faults=[{"sensor": "ds18b20", "code": "no_response"}]))
        self.assertEqual(len(self.queued()), 1)


class DeliveryTest(Base):
    """Node-gateway ack/retry and the replay of samples the node buffered."""

    def statuses(self):
        return [(a["seq"], a["status"]) for _, a in self.acks]

    def received(self):
        return self.outbox.db.execute("SELECT seq, age_s, status FROM received ORDER BY rowid").fetchall()

    def test_stored_sample_is_acknowledged(self):
        self.g.handle(TOPIC, telemetry(boot=3, seq=7))
        ((topic, ack),) = self.acks
        self.assertEqual(topic, f"smartflora/v1/{NODE}/ack")
        self.assertEqual(ack, {"node_id": NODE, "boot": 3, "seq": 7, "status": "accepted"})

    def test_ack_goes_out_only_after_the_sample_is_stored(self):
        stored = []
        self.g.publish = lambda *_: stored.append((len(self.queued()), self.outbox.is_new(NODE, 1, 0)))
        self.g.handle(TOPIC, telemetry())
        self.assertEqual(stored, [(1, False)])

    def test_resent_sample_is_acknowledged_again_but_stored_once(self):
        self.g.handle(TOPIC, telemetry())
        self.g.handle(TOPIC, telemetry(age_s=5))
        self.assertEqual(self.statuses(), [(0, "accepted"), (0, "duplicate")])
        self.assertEqual(len(self.queued()), 1)

    def test_throttled_sample_is_acknowledged(self):
        self.g.handle(TOPIC, telemetry(seq=0))
        self.g.handle(TOPIC, telemetry(seq=1))
        self.assertEqual(self.statuses(), [(0, "accepted"), (1, "accepted")])

    def test_sample_that_can_never_be_accepted_is_rejected(self):
        self.g.handle(TOPIC, telemetry(seq=1, readings={}))
        self.g.handle(TOPIC, telemetry(seq=2, age_s=-1))
        self.g.handle(TOPIC, telemetry(seq=3, age_s=1.5))
        self.g.handle(TOPIC, telemetry(seq=4, age_s=gw.MAX_AGE_S + 1))
        self.assertEqual(self.statuses(), [(1, "rejected"), (2, "rejected"), (3, "rejected"), (4, "rejected")])
        self.assertEqual(self.queued(), [])

    def test_message_without_a_readable_key_gets_no_ack(self):
        for raw in (b"not json", b"[]", telemetry(boot=-1), telemetry(seq=2**70)):
            self.g.handle(TOPIC, raw)
        self.assertEqual(self.acks, [])

    def test_no_ack_when_storing_fails_and_the_resend_is_kept(self):
        add = self.outbox.add

        def disk_full(*args, **kwargs):
            raise sqlite3.OperationalError("database or disk is full")

        self.outbox.add = disk_full
        with self.assertLogs("gateway", "ERROR"):
            self.g.handle(TOPIC, telemetry())
        self.assertEqual(self.acks, [])
        self.outbox.add = add
        self.g.handle(TOPIC, telemetry(age_s=5))
        self.assertEqual(self.statuses(), [(0, "accepted")])
        self.assertEqual(len(self.queued()), 1)  # the failed attempt did not throttle it

    def test_late_sample_keeps_its_time(self):
        self.g.handle(TOPIC, telemetry(age_s=600))
        self.assertEqual(self.queued()[0]["ts"], "2026-11-19T11:50:00.000Z")

    def test_node_ts_wins_over_age(self):
        self.g.handle(TOPIC, telemetry(ts="2026-11-19T11:00:00Z", age_s=600))
        self.assertEqual(self.queued()[0]["ts"], "2026-11-19T11:00:00.000Z")

    def test_backlog_is_throttled_by_sample_time(self):
        for seq in range(13):  # one minute of samples, 5 s apart, delivered at once after 10 minutes
            self.g.handle(TOPIC, telemetry(seq=seq, age_s=600 - 5 * seq))
        self.assertEqual([f["ts"][11:19] for f in self.queued()], ["11:50:00", "11:50:30", "11:51:00"])
        self.assertEqual(len(self.acks), 13)

    def test_old_sample_does_not_drive_the_control_loop(self):
        self.clock = 1000.0
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "offline"}))
        self.g.handle(TOPIC, telemetry(seq=0, age_s=gw.STALE_SAMPLE_S + 1))
        self.assertEqual(self.g.node_readings(), ({}, {NODE}))
        self.g.handle(TOPIC, telemetry(seq=1, age_s=10))
        latest, offline = self.g.node_readings()
        self.assertEqual(latest[NODE][0], 990.0)
        self.assertEqual(offline, set())

    def test_delivery_log(self):
        self.g.handle(TOPIC, telemetry(seq=0, age_s=20))
        self.g.handle(TOPIC, telemetry(seq=0, age_s=25))
        self.g.handle(TOPIC, telemetry(seq=1, readings={}))
        self.assertEqual(self.received(), [(0, 20, "accepted"), (0, 25, "duplicate"), (1, 0, "rejected")])

    def test_old_delivery_log_is_pruned_at_start(self):
        self.outbox.add(None, received=(NODE, 1, 0, 0, "2000-01-01T00:00:00.000Z", "accepted"))
        self.outbox.add(None, received=(NODE, 1, 1, 0, gw.iso(datetime.now(timezone.utc)), "accepted"))
        gw.Outbox(os.path.join(self.dir.name, "outbox.db")).db.close()
        self.assertEqual(self.received(), [(1, 0, "accepted")])


class FakeSink:
    def __init__(self, outcomes):
        self.outcomes = list(outcomes)  # exceptions to raise, or None for success
        self.written = []

    def write(self, frames):
        outcome = self.outcomes.pop(0) if self.outcomes else None
        if outcome:
            raise outcome
        self.written.append(frames)


class FakeRef:
    def __init__(self, path, sets=None):
        self.path = path
        self.sets = sets if sets is not None else []

    def set(self, data, merge=None):
        self.sets.append((self.path, data, merge))

    def collection(self, name):
        return FakeRef(self.path + "/" + name, self.sets)

    def document(self, name):
        return FakeRef(self.path + "/" + name, self.sets)


class FakeBatch:
    def __init__(self, sets):
        self.sets = sets

    def set(self, ref, data, merge=None):
        self.sets.append((ref.path, data, merge))

    def commit(self):
        pass


class FakeDb(FakeRef):
    def __init__(self):
        super().__init__("")

    def batch(self):
        return FakeBatch(self.sets)


JPEG = b"\xff\xd8" + b"\x00" * 100 + b"\xff\xd9"
CAMERA = "cam-a4cf12b07e99"
IMAGE_TOPIC = f"smartflora/v1/{CAMERA}/image"


class ImageTest(Base):
    def test_image_is_kept_for_upload(self):
        self.g.handle(IMAGE_TOPIC, JPEG)
        self.assertEqual(self.g.take_images(), [(CAMERA, self.g.now(), JPEG)])
        self.assertEqual(self.g.take_images(), [])
        self.assertEqual(self.queued(), [])  # images skip the outbox

    def test_not_a_jpeg_is_dropped(self):
        for raw in (b"", b"hello", b"\xff\xd8" + b"\x00" * 10, b"\xff\xd8" + b"\x00" * gw.MAX_IMAGE + b"\xff\xd9"):
            self.g.handle(IMAGE_TOPIC, raw)
        self.assertEqual(self.g.take_images(), [])

    def test_images_are_throttled_per_camera(self):
        other = b"\xff\xd8" + b"\x01" * 10 + b"\xff\xd9"
        self.g.handle(IMAGE_TOPIC, JPEG)
        self.clock = 59
        self.g.handle(IMAGE_TOPIC, other)
        self.assertEqual([i[2] for i in self.g.take_images()], [JPEG])
        self.clock = 60
        self.g.handle(IMAGE_TOPIC, other)
        self.assertEqual([i[2] for i in self.g.take_images()], [other])

    def test_newest_image_replaces_a_pending_one(self):
        self.g.image_interval_s = 0
        newer = b"\xff\xd8" + b"\x02" * 10 + b"\xff\xd9"
        self.g.handle(IMAGE_TOPIC, JPEG)
        self.g.handle(IMAGE_TOPIC, newer)
        self.assertEqual([i[2] for i in self.g.take_images()], [newer])

    def test_pictures_come_from_cameras_and_everything_else_from_nodes(self):
        self.g.handle(f"smartflora/v1/{NODE}/image", JPEG)
        self.g.handle(f"smartflora/v1/{CAMERA}/status", json.dumps({"node_id": CAMERA, "state": "online"}))
        self.assertEqual(self.g.take_images(), [])
        self.assertEqual(self.queued(), [])

    def test_sink_replaces_the_picture_and_keeps_the_pairing(self):
        db = FakeDb()
        ts = datetime(2026, 11, 19, 12, 0, 0, tzinfo=timezone.utc)
        gw.FirestoreSink(GW, db=db).write_image(CAMERA, ts, JPEG)
        self.assertEqual(db.sets, [(f"/gateways/{GW}/cameras/{CAMERA}", {"ts": ts, "jpeg": JPEG}, ["ts", "jpeg"])])


class ForgetTest(Base):
    def test_a_deleted_pot_is_dropped_and_its_retained_status_cleared(self):
        sent = []
        self.g.publish = lambda topic, payload, retain=False: sent.append((topic, payload, retain))
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "offline"}))
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        self.g.forget(NODE)
        self.assertEqual(sent, [(STATUS_TOPIC, "", True)])
        self.assertEqual(self.g.node_readings(), ({}, set()))
        self.assertEqual(self.g.node_safety(), (True, False))  # a stop is not released from the web
        with self.assertNoLogs("gateway", "WARNING"):
            self.g.handle(STATUS_TOPIC, b"")  # our own clear comes back


class SinkTest(unittest.TestCase):
    def frame(self, type_, payload, id_="f1"):
        return {"id": id_, "type": type_, "ts": "2026-11-19T12:00:00.000Z", "payload": payload}

    def test_telemetry_is_stored_per_node(self):
        db = FakeDb()
        readings = {"soil_moisture_pct": 40}
        p = {"node_id": NODE, "readings": readings, "faults": []}
        gw.FirestoreSink(GW, db=db).write([self.frame("telemetry", p)])
        by_path = {path: (data, merge) for path, data, merge in db.sets}
        self.assertEqual(by_path[f"/gateways/{GW}"], ({}, True))  # created empty, dashboard fields untouched
        history, _ = by_path[f"/gateways/{GW}/nodes/{NODE}/readings/f1"]
        self.assertEqual(history["readings"], readings)
        latest, merge = by_path[f"/gateways/{GW}/nodes/{NODE}"]
        self.assertEqual(latest["latest"]["readings"], readings)
        self.assertEqual(merge, ["latest"])  # replaces `latest` whole, so a vanished sensor does not linger

    def test_a_mode_from_the_touchscreen_changes_only_the_modes_field(self):
        db = FakeDb()
        gw.FirestoreSink(GW, db=db).write([self.frame("mode", {"mode": "auto"})])
        by_path = {path: (data, merge) for path, data, merge in db.sets}
        self.assertEqual(by_path[f"/gateways/{GW}"], ({"control_config": {"mode": "auto"}}, ["control_config.mode"]))

    def test_status_is_stored_per_node_and_house_created_once(self):
        db = FakeDb()
        sink = gw.FirestoreSink(GW, db=db)
        p = {"node_id": NODE, "state": "offline"}
        sink.write([self.frame("node_status", p)])
        sink.write([self.frame("node_status", p, "f2")])
        node_writes = [(d, m) for path, d, m in db.sets if path.endswith("/nodes/" + NODE)]
        self.assertEqual(node_writes[0][0]["status"]["state"], "offline")
        self.assertEqual(node_writes[0][1], ["status"])
        self.assertEqual([path for path, _, _ in db.sets].count(f"/gateways/{GW}"), 1)

    def test_history_gets_expire_at_for_ttl_while_latest_does_not(self):
        db = FakeDb()
        readings = {"soil_moisture_pct": 40}
        gw.FirestoreSink(GW, db=db, retention_days=30).write([self.frame("telemetry", {"node_id": NODE, "readings": readings, "faults": []})])
        by_path = {path: data for path, data, _ in db.sets}
        history = by_path[f"/gateways/{GW}/nodes/{NODE}/readings/f1"]
        self.assertEqual(history["expire_at"], history["ts"] + timedelta(days=30))
        self.assertNotIn("expire_at", by_path[f"/gateways/{GW}/nodes/{NODE}"]["latest"])

        db2 = FakeDb()
        gw.FirestoreSink(GW, db=db2, retention_days=0).write([self.frame("telemetry", {"node_id": NODE, "readings": readings, "faults": []})])
        by_path2 = {path: data for path, data, _ in db2.sets}
        self.assertNotIn("expire_at", by_path2[f"/gateways/{GW}/nodes/{NODE}/readings/f1"])


class MqttConfigTest(unittest.TestCase):
    def test_plaintext_and_tls_defaults(self):
        class FakeClient:
            def __init__(self):
                self.creds = None
                self.tls = None

            def username_pw_set(self, user, password):
                self.creds = (user, password)

            def tls_set(self, ca_certs=None):
                self.tls = ca_certs

        c1 = FakeClient()
        self.assertEqual(gw.configure_mqtt(c1, {"host": "localhost", "user": "u", "password": "p"}), ("localhost", 1883))
        self.assertEqual(c1.creds, ("u", "p"))
        self.assertIsNone(c1.tls)

        c2 = FakeClient()
        self.assertEqual(gw.configure_mqtt(c2, {"host": "pi.local", "user": "u", "password": "p", "ca_cert": "/etc/mosquitto/certs/ca.crt"}), ("pi.local", 8883))
        self.assertEqual(c2.tls, "/etc/mosquitto/certs/ca.crt")


class UploadTest(unittest.TestCase):
    def run_upload(self, sink, frames=3):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as d:
            outbox = gw.Outbox(os.path.join(d, "o.db"))
            for i in range(frames):
                outbox.add({"id": str(i), "type": "node_status", "ts": "2026-11-19T12:00:00.000Z", "payload": {}})
            stop = threading.Event()
            real_wait = stop.wait
            stop.wait = lambda t: stop.set() if not outbox.batch()[0] else real_wait(0)  # quit once drained
            gw.upload_forever(outbox, sink, stop)
            return outbox.batch()[0]

    def test_frames_are_removed_after_success(self):
        sink = FakeSink([])
        self.assertEqual(self.run_upload(sink), [])
        self.assertEqual([f["id"] for f in sink.written[0]], ["0", "1", "2"])

    def test_transient_failure_keeps_frames_and_retries(self):
        sink = FakeSink([RuntimeError("offline")])
        self.assertEqual(self.run_upload(sink), [])
        self.assertEqual(len(sink.written), 1)  # second attempt delivered them

    def test_permanent_failure_drops_only_the_rejected_frame(self):
        # The batch is rejected, then written frame by frame: "0" succeeds, "1" is rejected, "2" succeeds.
        sink = FakeSink([gw.PermanentError("bad"), None, gw.PermanentError("bad")])
        with self.assertLogs("gateway", "ERROR"):
            self.assertEqual(self.run_upload(sink), [])
        self.assertEqual([[f["id"] for f in batch] for batch in sink.written], [["0"], ["2"]])

    def test_outage_while_writing_one_by_one_keeps_the_rest(self):
        sink = FakeSink([gw.PermanentError("bad"), None, RuntimeError("offline")])
        with self.assertLogs("gateway", "ERROR"):
            self.assertEqual(self.run_upload(sink), [])
        self.assertEqual([[f["id"] for f in batch] for batch in sink.written], [["0"], ["1", "2"]])


if __name__ == "__main__":
    unittest.main()
