import io
import json
import os
import tempfile
import unittest
import urllib.error
from datetime import datetime, timedelta, timezone

import alerts
import gateway as gw
from station import Station
from test_gateway import NODE, STATUS_TOPIC, TOPIC, FakeDb, GW, telemetry
from test_station import TANK, Clock, FakeSensors, controller

CFG = {**alerts.DEFAULTS, "hold_s": 60, "repeat_s": 1800}
SHORT = NODE[-4:].upper()


def readings(soil=65, temp=25, **over):
    return {"soil_moisture_pct": soil, "air_temp_c": temp, **over}


class ConditionTest(unittest.TestCase):
    def pot(self, latest=None, offline=(), pots=None, now=1000, started=0, **kw):
        found = alerts.node_conditions(latest or {}, set(offline), pots or {}, {}, now, started, CFG, **kw)
        return {c.key.replace(NODE, "n"): c for c in found}

    def test_pot_metrics_are_compared_with_the_pots_ranges(self):
        c = self.pot({NODE: (999, readings(soil=40, temp=33))})
        self.assertTrue(c["pot_low|n|soil"].active)
        self.assertFalse(c["pot_high|n|soil"].active)
        self.assertTrue(c["pot_high|n|temp"].active)
        self.assertEqual(c["pot_low|n|soil"].payload,
                         {"kind": "pot_low", "node_id": NODE, "metric": "soil", "limit": 55, "value": 40})
        own = self.pot({NODE: (999, readings(soil=40))}, pots={NODE: {"ranges": {"soil": [30, 50]}}})
        self.assertFalse(own["pot_low|n|soil"].active)

    def test_offline_pot_says_nothing_about_its_readings(self):
        for kw in ({"offline": [NODE]}, {"now": 1200}):  # said goodbye, or silent for too long
            c = self.pot({NODE: (999, readings(soil=40))}, **kw)
            self.assertTrue(c["pot_offline|n"].active)
            self.assertIsNone(c["pot_low|n|soil"].active)

    def test_a_pot_not_yet_heard_from_is_unknown_at_first(self):
        known = {NODE: {"name": "A"}}
        self.assertIsNone(self.pot(pots=known, now=100, started=0)["pot_offline|n"].active)
        self.assertTrue(self.pot(pots=known, now=121, started=0)["pot_offline|n"].active)

    def test_archived_pots_are_left_alone(self):
        self.assertEqual(self.pot(offline=[NODE], pots={NODE: {"archived": True}}), {})

    def test_failed_sensor(self):
        c = self.pot({NODE: (999, readings(soil=None, soil_temp_c=20))})
        self.assertTrue(c["pot_sensor|n|soil_moisture_pct"].active)
        self.assertFalse(c["pot_sensor|n|soil_temp_c"].active)
        self.assertNotIn("pot_sensor|n|light_lux", c)  # not installed
        self.assertIsNone(c["pot_low|n|soil"].active)

    def test_without_ranges_only_presence_and_sensors_are_checked(self):
        c = self.pot({NODE: (999, readings(soil=1))}, ranges=False)
        self.assertNotIn("pot_low|n|soil", c)
        self.assertIn("pot_offline|n", c)

    def test_tank(self):
        def tank(r, at=999, control=None, **cfg):
            found = alerts.tank_conditions((at, r), control or {}, 1000, {**CFG, **cfg})
            return {c.key: c.active for c in found}

        c = tank({"water_level_pct": 15, "water_tds_ppm": 1600})
        self.assertEqual((c["water_low"], c["tds_high"], c["tank_sensor|tds"]), (True, True, False))
        self.assertNotIn("tds_low", c)
        c = tank({"water_level_pct": None, "water_tds_ppm": 100}, tds_min_ppm=200)
        self.assertEqual((c["tank_sensor|ultrasonic"], c["water_low"], c["tds_low"]), (True, None, True))
        c = tank({"water_level_pct": 15, "water_tds_ppm": 100}, at=900)  # old sample
        self.assertEqual((c["water_low"], c["tank_sensor|tds"]), (None, None))
        self.assertTrue(tank({}, control={"pump_reason": "max_runtime"})["pump_max_runtime"])
        stopped = tank({}, control={"pump_reason": "emergency_stop"})
        self.assertEqual((stopped["emergency_stop"], stopped["pump_max_runtime"]), (True, False))
        self.assertFalse(tank({})["emergency_stop"])


class TrackerTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "o.db"))
        self.tracker = alerts.Tracker(self.outbox, 60, 1800)

    def at(self, t, active, **kw):
        condition = alerts.Condition("k", active, {"kind": "water_low"}, **kw)
        return [e["state"] for e in self.tracker.update([condition], t, 1_000_000 + t)]

    def test_a_change_must_last(self):
        self.assertEqual(self.at(0, True), [])
        self.assertEqual(self.at(30, False), [])  # a blip
        self.assertEqual(self.at(40, True), [])
        self.assertEqual(self.at(99, True), [])
        self.assertEqual(self.at(100, True), ["raised"])
        self.assertEqual(self.at(500, True), [])  # said once
        self.assertEqual(self.at(600, False), [])
        self.assertEqual(self.at(660, False), ["cleared"])
        self.assertEqual(self.at(700, False), [])

    def test_unknown_changes_nothing_and_restarts_the_hold(self):
        self.at(0, True)
        self.assertEqual(self.at(60, True), ["raised"])
        self.assertEqual(self.at(100, None), [])
        self.assertEqual(self.at(900, None), [])
        self.assertEqual(self.at(910, False), [])
        self.assertEqual(self.at(940, None), [])
        self.assertEqual(self.at(970, False), [])
        self.assertEqual(self.at(1030, False), ["cleared"])

    def test_a_problem_that_returns_soon_is_reported_only_if_it_stays(self):
        self.at(0, True)
        self.at(60, True)
        self.at(100, False)
        self.assertEqual(self.at(160, False), ["cleared"])
        self.at(200, True)
        self.assertEqual(self.at(260, True), [])  # too soon after the first report
        self.at(300, False)
        self.assertEqual(self.at(360, False), [])  # so its end is not news either
        self.at(400, True)
        self.assertEqual(self.at(460, True), [])
        self.assertEqual(self.at(1859, True), [])
        self.assertEqual(self.at(1860, True), ["raised"])  # still there 30 min after the last report

    def test_every_emergency_stop_is_told_however_soon(self):
        for t in (0, 10, 20):
            self.assertEqual(self.at(t, True, hold=0, repeat=0), ["raised"])
            self.assertEqual(self.at(t + 5, False, hold=0, repeat=0), ["cleared"])
        self.assertIn("ฉุกเฉิน", alerts.describe({"kind": "emergency_stop", "state": "raised"}, {}))
        self.assertIn("ปลด", alerts.describe({"kind": "emergency_stop", "state": "cleared"}, {}))

    def test_what_was_reported_survives_a_restart(self):
        self.at(0, True)
        self.at(60, True)
        self.tracker = alerts.Tracker(self.outbox, 60, 1800)
        self.assertEqual(self.at(5, True), [])
        self.at(10, False)
        self.assertEqual(self.at(70, False), ["cleared"])

    def test_an_event_is_reported_at_once_and_ends_silently(self):
        self.assertEqual(self.at(0, True, hold=0, announce_end=False), ["raised"])
        self.assertEqual(self.at(1, False, hold=0, announce_end=False), [])


class Response:
    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def http_error(code, body=b"", headers=None):
    return urllib.error.HTTPError("https://discord.test", code, "no", headers or {}, io.BytesIO(body))


class DiscordTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "o.db"))
        self.t = 1000.0
        self.outcomes, self.requests = [], []
        self.discord = self.make()

    def make(self):
        def opener(request, timeout):
            self.requests.append(request)
            outcome = self.outcomes.pop(0) if self.outcomes else None
            if outcome:
                raise outcome
            return Response()

        return alerts.Discord("secret-token", "123", self.outbox, opener, mono=lambda: self.t, wall=lambda: self.t)

    def sent(self):
        return [json.loads(r.data)["content"] for r in self.requests]

    def queued(self):
        return [m["text"] for m in self.outbox.load("discord") or []]

    def test_request(self):
        self.discord.add(["a", "b"])
        self.discord.send()
        (r,) = self.requests
        self.assertEqual(r.full_url, "https://discord.com/api/v10/channels/123/messages")
        self.assertEqual(r.get_header("Authorization"), "Bot secret-token")
        self.assertTrue(r.get_header("User-agent").startswith("DiscordBot ("))
        body = json.loads(r.data)
        self.assertEqual(body["content"], "a\nb")
        self.assertEqual(body["allowed_mentions"], {"parse": []})
        self.assertTrue(body["enforce_nonce"])
        self.assertLessEqual(len(body["nonce"]), 25)
        self.assertEqual(self.queued(), [])

    def test_long_batches_are_split(self):
        self.discord.add(["x" * 1500, "y" * 1500, "z" * 3000])
        self.assertEqual([len(t) for t in self.queued()], [1500, 1500, 2000])

    def test_no_network_keeps_the_message_and_retries_with_the_same_nonce(self):
        self.outcomes = [urllib.error.URLError("offline"), None]
        self.discord.add(["a"])
        with self.assertLogs("alerts", "WARNING"):
            self.discord.send()
        self.assertEqual(self.queued(), ["a"])
        self.discord.send()  # backing off
        self.assertEqual(len(self.requests), 1)
        self.t += 5
        self.discord = self.make()  # the queue survives a restart
        self.discord.send()
        self.assertEqual(self.sent(), ["a", "a"])
        self.assertEqual(*[json.loads(r.data)["nonce"] for r in self.requests])
        self.assertEqual(self.queued(), [])

    def test_rate_limit_waits_as_asked(self):
        self.outcomes = [http_error(429, b'{"retry_after": 42.5}'), None]
        self.discord.add(["a"])
        with self.assertLogs("alerts", "WARNING"):
            self.discord.send()
        self.t += 42
        self.discord.send()
        self.assertEqual(len(self.requests), 1)
        self.t += 1
        self.discord.send()
        self.assertEqual(self.queued(), [])
        self.assertEqual(alerts.retry_after(http_error(429, b"<html>", {"Retry-After": "7"})), 7)

    def test_bad_token_keeps_the_message_and_waits_long(self):
        self.outcomes = [http_error(401)]
        self.discord.add(["a"])
        with self.assertLogs("alerts", "WARNING") as logs:
            self.discord.send()
        self.assertNotIn("secret-token", "".join(logs.output))
        self.assertEqual(self.queued(), ["a"])
        self.t += 899
        self.discord.send()
        self.assertEqual(len(self.requests), 1)

    def test_a_rejected_message_does_not_block_the_next(self):
        self.outcomes = [http_error(400), None]
        self.discord.add(["bad" * 600, "good" * 400])
        with self.assertLogs("alerts", "ERROR"):
            self.discord.send()
        self.assertEqual(len(self.requests), 2)
        self.assertEqual(self.queued(), [])

    def test_old_news_is_dropped(self):
        self.discord.add(["a"])
        self.t += 24 * 3600 + 1
        with self.assertLogs("alerts", "WARNING"):
            self.discord.send()
        self.assertEqual(self.requests, [])


class AlerterTest(unittest.TestCase):
    """The whole path: node messages and the tank in, alert frames and a Discord message out."""

    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.clock = Clock()
        self.time = datetime(2026, 12, 5, 3, 0, tzinfo=timezone.utc)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "o.db"))
        self.g = gw.Gateway(self.outbox, 30)
        self.g.mono = self.clock
        self.g.now = lambda: self.time
        self.sensors = FakeSensors()
        self.station = Station(self.g, controller(self.clock, level=None), self.sensors, TANK, 30)
        self.messages = []

        def opener(request, timeout):
            self.messages.append(json.loads(request.data)["content"])
            return Response()

        discord = alerts.Discord("t", "1", self.outbox, opener, mono=self.clock, wall=lambda: self.time.timestamp())
        self.alerter = alerts.Alerter(self.g, self.station, {"hold_s": 10}, discord, "SmartFlora · 3456")

    def run_for(self, seconds, **pot):
        for i in range(seconds // 5):
            self.clock.t += 5
            self.time += timedelta(seconds=5)
            self.seq = getattr(self, "seq", 0) + 1
            if pot:
                self.g.handle(TOPIC, telemetry(seq=self.seq, readings=readings(**pot)))
            self.station.step()
            self.alerter.step()

    def alerts(self):
        return [f["payload"] for f in self.outbox.batch(1000)[1] if f["type"] == "alert"]

    def test_dry_soil_and_a_lost_pot(self):
        self.station.set_pots({NODE: {"name": "มะเขือ @everyone"}})
        self.run_for(30, soil=65)
        self.assertEqual((self.alerts(), self.messages), ([], []))
        self.run_for(30, soil=40)
        self.assertEqual([(a["kind"], a["state"]) for a in self.alerts()], [("pot_low", "raised")])
        self.assertEqual(self.messages, ["**SmartFlora · 3456**\n🟠 มะเขือ @everyone: ความชื้นดินต่ำ 40 % (เกณฑ์ 55 %)"])
        self.run_for(30, soil=65)
        self.assertIn("ความชื้นดินกลับมาอยู่ในช่วง", self.messages[-1])
        self.g.handle(STATUS_TOPIC, json.dumps({"node_id": NODE, "state": "offline"}))
        self.run_for(30)
        self.assertEqual(self.alerts()[-1], {"kind": "pot_offline", "node_id": NODE, "state": "raised"})
        self.assertIn("ขาดการติดต่อ", self.messages[-1])

    def test_low_tank(self):
        self.sensors.d = 38.0  # about 6 % full
        self.run_for(30)
        (alert,) = self.alerts()
        self.assertEqual((alert["kind"], alert["state"], alert["limit"]), ("water_low", "raised", 20))
        self.assertIn("ถังน้ำ: น้ำเหลือน้อย", self.messages[0])

    def test_start_is_announced_once_in_a_while(self):
        self.alerter.announce_start()
        self.alerter.announce_start()
        self.time += timedelta(seconds=1800)
        self.alerter.announce_start()
        self.assertEqual([a["kind"] for a in self.alerts()], ["gateway_started"] * 2)

    def test_dht22_wire_key_uses_am2301_label_in_discord_text(self):
        text = alerts.describe({"kind": "pot_sensor", "state": "raised", "node_id": NODE, "sensor": "dht22"}, {})
        self.assertIn("AM2301/DHT21 (อากาศ)", text)

    def test_without_discord_the_dashboard_still_gets_them(self):
        a = alerts.build({"gateway_id": GW}, self.g, None)
        self.assertIsNone(a.discord)
        a.announce_start()
        self.assertEqual(len(self.alerts()), 1)

    def test_frames_reach_firestore(self):
        db = FakeDb()
        frame = self.g._frame("alert", self.time, {"kind": "water_low", "state": "raised", "value": 5})
        state = self.g._frame("control_state", self.time, {"mode": "auto", "pump": "on", "fan": "off"})
        gw.FirestoreSink(GW, db=db).write([frame, state])
        by_path = {path: data for path, data, _ in db.sets}
        self.assertEqual(by_path[f"/gateways/{GW}/alerts/{frame['id']}"]["kind"], "water_low")
        self.assertEqual(by_path[f"/gateways/{GW}/control_history/{state['id']}"]["pump"], "on")
        self.assertEqual(by_path[f"/gateways/{GW}"], {"control": {"ts": self.time, "mode": "auto", "pump": "on", "fan": "off"}})


if __name__ == "__main__":
    unittest.main()
