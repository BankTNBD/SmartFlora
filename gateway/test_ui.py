import json
import os
import stat
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

import alerts
import gateway as gw
import settings
import ui
from station import Station
from test_gateway import NODE, telemetry
from test_station import TANK, Clock, FakeSensors, controller

BASE = {
    "gateway_id": "gw-0123456789ab",
    "tank": {**TANK, "trig_pin": 21},
    "control": {"pump_max_on_s": 60, "pump_pulse_s": 10},
    "upload": {"telemetry_interval_s": 30},
    "hardware": {"driver": "simulate"},
    "ui": {},
}
PIN = "2468"


class UiTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.config_path = os.path.join(self.tmp.name, "gateway.toml")
        outbox = gw.Outbox(os.path.join(self.tmp.name, "o.db"))
        self.g = gw.Gateway(outbox, 30)
        self.g.mono = self.clock
        self.g.now = lambda: datetime(2026, 12, 7, 3, 0, tzinfo=timezone.utc)
        self.station = Station(self.g, controller(self.clock, level=None), FakeSensors(), TANK, 30)
        self.alerter = alerts.Alerter(self.g, self.station)
        self.restarted = threading.Event()
        self.ui = self.make()

    def make(self, cfg=None):
        cfg = cfg or BASE
        return ui.Ui(cfg, BASE, self.config_path, self.g, self.station, self.alerter, self.restarted.set)

    def call(self, method, path, body=None, host="localhost:8080", origin=None, cookie="", content_type="application/json", ui_=None):
        raw = b"" if body is None else json.dumps(body).encode()
        resp = (ui_ or self.ui).dispatch(ui.Request(method, path, host, origin, content_type, cookie, raw))
        return resp, json.loads(resp.body) if resp.content_type == "application/json" else None

    def login(self, pin=PIN, ui_=None):
        resp, data = self.call("POST", "/api/login", {"pin": pin}, ui_=ui_)
        cookie = resp.headers.get("Set-Cookie", "").split(";")[0]
        return resp, data, cookie

    def with_pin(self):
        ui.set_pin(ui.pin_path(self.config_path), PIN)
        return self.login()[2]


class StateTest(UiTest):
    def test_state_shows_the_tank_pots_and_control(self):
        self.station.step()
        self.g.handle(f"smartflora/v1/{NODE}/telemetry", telemetry(readings={"soil_moisture_pct": 41.0}))
        self.station.set_pots({NODE: {"name": "Tomato 1", "plant": "Basil"}})
        resp, data = self.call("GET", "/api/state")
        self.assertEqual(resp.status, 200)
        self.assertEqual(data["control"], {"mode": "manual", "pump": "off", "fan": "off"})
        self.assertEqual(data["tank"]["level_pct"], 50)
        self.assertFalse(data["tank"]["stale"])
        pot = data["pots"][0]
        self.assertEqual((pot["name"], pot["plant"], pot["online"]), ("Tomato 1", "Basil", True))
        self.assertEqual(pot["readings"]["soil_moisture_pct"], 41.0)
        self.assertEqual(pot["ranges"]["soil"], [50, 70])  # Basil's
        self.assertEqual(data["system"]["pending_frames"], len(self.g.outbox.batch(1000)[1]))
        self.assertEqual(data["auth"], {"signed_in": False, "pin_set": False, "lan": False})

    def test_archived_pots_are_left_out_and_an_old_reading_marks_a_pot_offline(self):
        self.g.handle(f"smartflora/v1/{NODE}/telemetry", telemetry())
        self.clock.t += 200
        self.assertFalse(self.call("GET", "/api/state")[1]["pots"][0]["online"])
        self.station.set_pots({NODE: {"archived": True}})
        self.assertEqual(self.call("GET", "/api/state")[1]["pots"], [])

    def test_an_old_tank_sample_is_marked_stale(self):
        self.station.step()
        self.clock.t += 60
        self.assertTrue(self.call("GET", "/api/state")[1]["tank"]["stale"])

    def test_open_problems_come_from_the_alerts_not_yet_cleared(self):
        raised = {"kind": "water_low", "state": "raised", "value": 12, "limit": 20}
        self.alerter.report([raised], {})
        self.alerter.report([{"kind": "pot_offline", "state": "raised", "node_id": NODE}], {})
        data = self.call("GET", "/api/state")[1]
        self.assertEqual([i["event"]["kind"] for i in data["alerts"]["open"]], ["water_low", "pot_offline"])
        self.alerter.report([{"kind": "water_low", "state": "cleared"}], {})
        data = self.call("GET", "/api/state")[1]
        self.assertEqual([i["event"]["kind"] for i in data["alerts"]["open"]], ["pot_offline"])
        self.assertEqual(len(data["alerts"]["recent"]), 3)
        self.assertEqual(data["alerts"]["recent"][0]["event"]["state"], "cleared")  # newest first

    def test_news_is_listed_but_never_stays_open(self):
        self.alerter.report([{"kind": "gateway_started", "state": "raised"}, {"kind": "pump_max_runtime", "state": "raised"}], {})
        data = self.call("GET", "/api/state")[1]
        self.assertEqual(data["alerts"]["open"], [])
        self.assertEqual(len(data["alerts"]["recent"]), 2)

    def test_the_charts_take_a_point_per_sample(self):
        self.station.step()
        self.ui.sample()
        self.ui.sample()
        charts = self.call("GET", "/api/state")[1]["charts"]
        self.assertEqual([v for _, v in charts["level"]], [50, 50])
        self.assertEqual(len(charts["tds"]), 2)

    def test_state_never_carries_a_secret(self):
        cfg = {**BASE, "mqtt": {"password": "hunter2"}, "discord": {"bot_token": "tok-123"}}
        ui_ = self.make(cfg)
        self.assertNotIn("hunter2", ui_.dispatch(ui.Request("GET", "/api/state")).body.decode())
        self.assertNotIn("tok-123", ui_.dispatch(ui.Request("GET", "/api/config")).body.decode())


class SwitchTest(UiTest):
    def test_pump_and_fan_are_switched_through_the_controllers_rules(self):
        self.station.step()
        resp, data = self.call("POST", "/api/actuator", {"actuator": "pump", "state": "on"})
        self.assertEqual((resp.status, data), (200, {"ok": True}))
        self.assertTrue(self.station.controller.relays.state["pump"])
        self.call("POST", "/api/actuator", {"actuator": "pump", "state": "off"})
        self.assertFalse(self.station.controller.relays.state["pump"])

    def test_refused_switches_say_why(self):
        self.station.step()
        self.station.controller.set_safety(True, False)
        resp, data = self.call("POST", "/api/actuator", {"actuator": "fan", "state": "on"})
        self.assertEqual((resp.status, data), (409, {"ok": False, "error": "emergency_stop"}))
        self.station.controller.set_safety(False, False)
        self.station.set_mode("auto")
        self.assertEqual(self.call("POST", "/api/actuator", {"actuator": "fan", "state": "on"})[1]["error"], "not_manual_mode")

    def test_bad_requests(self):
        for body in ({"actuator": "heater", "state": "on"}, {"actuator": "pump", "state": "maybe"}, {"actuator": "pump"}, {}):
            self.assertEqual(self.call("POST", "/api/actuator", body)[0].status, 400, body)
        self.assertEqual(self.call("POST", "/api/mode", {"mode": "sleep"})[0].status, 400)

    def test_the_mode_is_set_and_queued_for_the_cloud(self):
        resp, data = self.call("POST", "/api/mode", {"mode": "auto"})
        self.assertEqual((resp.status, data), (200, {"ok": True}))
        self.assertEqual(self.station.controller.mode, "auto")
        self.assertEqual([f["payload"] for f in self.g.outbox.batch(1000)[1] if f["type"] == "mode"], [{"mode": "auto"}])


class SafetyOfTheRequestTest(UiTest):
    def test_a_page_on_another_site_cannot_reach_it(self):
        for host in ("evil.example.com", "evil.example.com:8080", "192.168.1.5:8080", ""):
            self.assertEqual(self.call("GET", "/api/state", host=host)[0].status, 403, host)
        for host in ("localhost:8080", "127.0.0.1:8080", "[::1]:8080", "localhost"):
            self.assertEqual(self.call("GET", "/api/state", host=host)[0].status, 200, host)

    def test_a_post_from_another_origin_or_without_json_is_refused(self):
        body = {"actuator": "fan", "state": "on"}
        self.assertEqual(self.call("POST", "/api/actuator", body, origin="http://evil.example.com")[0].status, 403)
        self.assertEqual(self.call("POST", "/api/actuator", body, origin="http://localhost:8080")[0].status, 200)
        self.assertEqual(self.call("POST", "/api/actuator", body, content_type="text/plain")[0].status, 415)
        self.assertEqual(self.call("POST", "/api/actuator", body, content_type="application/x-www-form-urlencoded")[0].status, 415)
        self.assertEqual(self.ui.dispatch(ui.Request("POST", "/api/actuator", content_type="application/json", body=b"{x"))
                         .status, 400)
        self.assertEqual(self.ui.dispatch(ui.Request("POST", "/api/actuator", content_type="application/json", body=b"[1]"))
                         .status, 400)

    def test_responses_carry_the_security_headers(self):
        h = self.call("GET", "/api/state")[0].headers
        self.assertEqual(h["X-Frame-Options"], "DENY")
        self.assertIn("default-src 'self'", h["Content-Security-Policy"])
        self.assertEqual(h["Cache-Control"], "no-store")

    def test_unknown_routes(self):
        self.assertEqual(self.call("GET", "/api/nope")[0].status, 404)
        self.assertEqual(self.call("GET", "/../gateway.py")[0].status, 404)
        self.assertEqual(self.call("GET", "/api/mode")[0].status, 404)


class LoginTest(UiTest):
    def test_without_a_pin_nobody_gets_in(self):
        resp, data, _ = self.login("1234")
        self.assertEqual((resp.status, data["error"]), (401, "no_pin"))
        self.assertEqual(self.call("GET", "/api/config")[0].status, 401)

    def test_the_pin_is_stored_hashed_and_privately(self):
        ui.set_pin(ui.pin_path(self.config_path), PIN)
        path = ui.pin_path(self.config_path)
        self.assertNotIn(PIN, path.read_text())
        self.assertEqual(stat.S_IMODE(os.stat(path).st_mode), 0o600)
        for bad in ("123", "123456789", "12ab", "", "١٢٣٤"):
            with self.assertRaises(ValueError):
                ui.set_pin(path, bad)
        self.assertTrue(ui.load_pin(path))

    def test_login_sets_a_strict_http_only_cookie_that_opens_the_settings(self):
        cookie = self.with_pin()
        resp = self.login()[0]
        self.assertIn("HttpOnly", resp.headers["Set-Cookie"])
        self.assertIn("SameSite=Strict", resp.headers["Set-Cookie"])
        self.assertEqual(self.call("GET", "/api/config", cookie=cookie)[0].status, 200)
        self.assertEqual(self.call("GET", "/api/config", cookie="sf_session=guess")[0].status, 401)
        self.assertTrue(self.call("GET", "/api/state", cookie=cookie)[1]["auth"]["signed_in"])

    def test_a_wrong_pin_five_times_locks_the_login_for_a_minute(self):
        cookie = self.with_pin()
        for _ in range(4):
            self.assertEqual(self.login("0000")[1]["error"], "wrong_pin")
        self.assertEqual(self.login("0000")[1]["error"], "locked")
        resp, data, _ = self.login(PIN)
        self.assertEqual((resp.status, data["error"]), (403, "locked"))  # the right PIN waits as well
        self.clock.t += ui.LOCKOUT_S + 1
        self.assertTrue(self.login(PIN)[1]["ok"])
        self.assertTrue(self.cookie_works(cookie))

    def cookie_works(self, cookie):
        return self.call("GET", "/api/config", cookie=cookie)[0].status == 200

    def test_a_login_ends_after_five_idle_minutes_and_lasts_while_in_use(self):
        cookie = self.with_pin()
        for _ in range(3):
            self.clock.t += ui.SESSION_S - 10
            self.assertTrue(self.cookie_works(cookie))  # each use renews it
        self.clock.t += ui.SESSION_S + 1
        self.assertFalse(self.cookie_works(cookie))

    def test_logout_ends_it(self):
        cookie = self.with_pin()
        self.call("POST", "/api/logout", cookie=cookie)
        self.assertFalse(self.cookie_works(cookie))

    def test_a_pin_that_is_not_a_string_is_just_wrong(self):
        self.with_pin()
        for pin in (None, 2468, ["2468"], {"a": 1}):
            self.assertEqual(self.call("POST", "/api/login", {"pin": pin})[1]["error"], "wrong_pin")


class ConfigTest(UiTest):
    def test_the_settings_need_a_login(self):
        self.with_pin()
        self.assertEqual(self.call("GET", "/api/config")[0].status, 401)
        self.assertEqual(self.call("POST", "/api/config", {"values": {"tank": {"water_temp_c": 30}}})[0].status, 401)
        self.assertEqual(self.call("POST", "/api/restart")[0].status, 401)
        self.assertFalse(self.restarted.wait(0.8))

    def test_saved_values_wait_for_a_restart_and_the_toml_is_not_touched(self):
        cookie = self.with_pin()
        toml = Path(self.config_path)
        toml.write_text('gateway_id = "gw-0123456789ab"\n')
        resp, data = self.call("POST", "/api/config", {"values": {"tank": {"water_temp_c": 30}}}, cookie=cookie)
        self.assertEqual(resp.status, 200)
        self.assertTrue(data["restart_needed"])
        field = next(f for f in data["fields"] if f["key"] == "water_temp_c")
        self.assertEqual(field["value"], 30.0)
        saved = json.loads(settings.overrides_path(self.config_path).read_text())
        self.assertEqual(saved, {"tank": {"water_temp_c": 30.0}})
        self.assertEqual(toml.read_text(), 'gateway_id = "gw-0123456789ab"\n')
        # a second save keeps the first
        self.call("POST", "/api/config", {"values": {"alerts": {"low_water_pct": 25}}}, cookie=cookie)
        saved = json.loads(settings.overrides_path(self.config_path).read_text())
        self.assertEqual(saved, {"alerts": {"low_water_pct": 25}, "tank": {"water_temp_c": 30.0}})

    def test_nothing_to_restart_when_the_value_is_the_running_one(self):
        cookie = self.with_pin()
        resp, data = self.call("POST", "/api/config", {"values": {"tank": {"water_temp_c": 25}}}, cookie=cookie)
        self.assertFalse(data["restart_needed"])

    def test_invalid_values_are_refused_and_nothing_is_saved(self):
        cookie = self.with_pin()
        for values in ({"control": {"pump_max_on_s": 9999}}, {"tank": {"trig_pin": 5}}, {"control": {"require_water_level": False}},
                       {"mqtt": {"password": "x"}}, {"tank": {"full_distance_cm": 39}}, "nope"):
            resp, data = self.call("POST", "/api/config", {"values": values}, cookie=cookie)
            self.assertEqual((resp.status, data["ok"]), (422, False), values)
        self.assertFalse(settings.overrides_path(self.config_path).exists())

    def test_the_form_lists_only_what_can_be_changed(self):
        cookie = self.with_pin()
        keys = {(f["section"], f["key"]) for f in self.call("GET", "/api/config", cookie=cookie)[1]["fields"]}
        self.assertIn(("control", "pump_max_on_s"), keys)
        self.assertNotIn(("tank", "trig_pin"), keys)
        self.assertNotIn(("control", "require_water_level"), keys)

    def test_restart_stops_the_service_after_the_answer(self):
        cookie = self.with_pin()
        resp, data = self.call("POST", "/api/restart", cookie=cookie)
        self.assertEqual((resp.status, data), (200, {"ok": True}))
        self.assertTrue(self.restarted.wait(3))


class NetworkTest(UiTest):
    def lan(self):
        return self.make({**BASE, "ui": {"host": "0.0.0.0", "allowed_hosts": ["smartflora-gw.local"]}})

    def test_on_the_network_everything_but_the_login_needs_the_pin(self):
        ui_ = self.lan()
        self.assertTrue(ui_.lan)
        ui.set_pin(ui.pin_path(self.config_path), PIN)
        for method, path in (("GET", "/api/state"), ("POST", "/api/actuator"), ("POST", "/api/mode")):
            resp, _ = self.call(method, path, {}, host="smartflora-gw.local", ui_=ui_)
            self.assertEqual(resp.status, 401, path)
        cookie = self.login(ui_=ui_)[2]
        self.assertEqual(self.call("GET", "/api/state", host="smartflora-gw.local", cookie=cookie, ui_=ui_)[0].status, 200)
        self.assertEqual(self.call("GET", "/api/state", host="other.local", cookie=cookie, ui_=ui_)[0].status, 403)

    def test_the_page_itself_is_open_so_the_login_can_be_shown(self):
        ui_ = self.lan()
        self.assertEqual(ui_.dispatch(ui.Request("GET", "/", host="localhost")).status, 200)

    def test_it_does_not_start_on_the_network_without_a_pin(self):
        cfg = {**BASE, "ui": {"host": "0.0.0.0"}}
        build = lambda: ui.build(cfg, BASE, self.config_path, self.g, self.station, self.alerter, self.restarted.set)
        with self.assertLogs("ui", "ERROR"):
            self.assertIsNone(build())
        ui.set_pin(ui.pin_path(self.config_path), PIN)
        self.assertIsNotNone(build())

    def test_no_ui_section_or_no_station_means_no_page(self):
        no_ui = {k: v for k, v in BASE.items() if k != "ui"}
        self.assertIsNone(ui.build(no_ui, no_ui, self.config_path, self.g, self.station, self.alerter, self.restarted.set))
        with self.assertLogs("ui", "WARNING"):
            self.assertIsNone(ui.build(BASE, BASE, self.config_path, self.g, None, self.alerter, self.restarted.set))

    def test_host_names_and_loopback(self):
        self.assertEqual([ui.host_name(h) for h in ("localhost:8080", "LOCALHOST", "[::1]:8080", "1.2.3.4:80", None)],
                         ["localhost", "localhost", "[::1]", "1.2.3.4", ""])
        self.assertTrue(all(ui.is_loopback(h) for h in ("127.0.0.1", "localhost", "::1")))
        self.assertFalse(any(ui.is_loopback(h) for h in ("0.0.0.0", "192.168.1.5", "smartflora-gw.local")))


class ServerTest(UiTest):
    def test_the_real_server_answers_on_its_port(self):
        ui_ = self.make({**BASE, "ui": {"port": 0}})
        port = ui_.start()
        self.addCleanup(ui_.server.server_close)
        self.addCleanup(ui_.server.shutdown)
        base = f"http://127.0.0.1:{port}"
        with urllib.request.urlopen(base + "/api/state", timeout=5) as r:
            self.assertEqual(r.status, 200)
            self.assertEqual(r.headers["X-Frame-Options"], "DENY")
            self.assertIn("control", json.loads(r.read()))
        post = urllib.request.Request(base + "/api/mode", b'{"mode": "auto"}', {"Content-Type": "application/json"})
        with urllib.request.urlopen(post, timeout=5) as r:
            self.assertEqual(json.loads(r.read()), {"ok": True})
        self.assertEqual(self.station.controller.mode, "auto")
        evil = urllib.request.Request(base + "/api/mode", b'{"mode": "manual"}', {"Content-Type": "application/json", "Host": "evil.example.com"})
        with self.assertRaises(urllib.error.HTTPError) as caught:
            urllib.request.urlopen(evil, timeout=5)
        self.assertEqual(caught.exception.code, 403)
        too_big = urllib.request.Request(base + "/api/mode", b"x" * (ui.MAX_BODY + 1), {"Content-Type": "application/json"})
        with self.assertRaises((urllib.error.HTTPError, OSError)):
            urllib.request.urlopen(too_big, timeout=5)
        self.assertEqual(self.station.controller.mode, "auto")


class PageFilesTest(UiTest):
    def test_the_page_files_are_served(self):
        for path, kind in (("/", "text/html"), ("/app.js", "text/javascript"), ("/style.css", "text/css")):
            resp = self.ui.dispatch(ui.Request("GET", path))
            self.assertEqual(resp.status, 200, path)
            self.assertTrue(resp.content_type.startswith(kind), path)
            self.assertGreater(len(resp.body), 100, path)

    def test_the_page_uses_no_inline_scripts_or_styles(self):
        html = self.ui.dispatch(ui.Request("GET", "/")).body.decode()
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)")  # the content-security-policy would block them
        self.assertNotIn("<style", html)
        self.assertNotIn(' style="', html)


if __name__ == "__main__":
    unittest.main()
