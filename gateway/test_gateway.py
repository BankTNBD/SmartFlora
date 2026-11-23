import json
import os
import tempfile
import threading
import unittest
from datetime import datetime, timezone

import gateway as gw

NODE = "node-a4cf12b07e10"
GW = "gw-b827eb123456"
TOPIC = f"smartflora/v1/{NODE}/telemetry"
STATUS_TOPIC = f"smartflora/v1/{NODE}/status"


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
        self.dir = tempfile.TemporaryDirectory()
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "outbox.db"))
        self.g = gw.Gateway(self.outbox, interval_s=30)
        self.clock = 0.0
        self.g.mono = lambda: self.clock
        self.g.now = lambda: datetime(2026, 11, 19, 12, 0, 0, tzinfo=timezone.utc)

    def tearDown(self):
        self.dir.cleanup()

    def queued(self):
        return self.outbox.batch()[1]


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

    def set(self, data):
        self.sets.append((self.path, data))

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
IMAGE_TOPIC = f"smartflora/v1/{NODE}/image"


class ImageTest(Base):
    def test_image_is_kept_for_upload(self):
        self.g.handle(IMAGE_TOPIC, JPEG)
        self.assertEqual(self.g.take_images(), [(NODE, self.g.now(), JPEG)])
        self.assertEqual(self.g.take_images(), [])
        self.assertEqual(self.queued(), [])  # images skip the outbox

    def test_not_a_jpeg_is_dropped(self):
        for raw in (b"", b"hello", b"\xff\xd8" + b"\x00" * 10, b"\xff\xd8" + b"\x00" * gw.MAX_IMAGE + b"\xff\xd9"):
            self.g.handle(IMAGE_TOPIC, raw)
        self.assertEqual(self.g.take_images(), [])

    def test_images_are_throttled_per_node(self):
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

    def test_sink_replaces_the_pots_latest_image(self):
        db = FakeDb()
        ts = datetime(2026, 11, 19, 12, 0, 0, tzinfo=timezone.utc)
        gw.FirestoreSink(GW, db=db).write_image(NODE, ts, JPEG)
        self.assertEqual(db.sets, [(f"/gateways/{GW}/nodes/{NODE}/camera/latest", {"ts": ts, "node_id": NODE, "jpeg": JPEG})])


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


class UploadTest(unittest.TestCase):
    def run_upload(self, sink, frames=3):
        with tempfile.TemporaryDirectory() as d:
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

    def test_permanent_failure_drops_frames(self):
        sink = FakeSink([gw.PermanentError("bad")])
        self.assertEqual(self.run_upload(sink), [])
        self.assertEqual(sink.written, [])


if __name__ == "__main__":
    unittest.main()
