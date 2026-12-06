import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from importlib.util import find_spec
from unittest.mock import patch

import ai
import alerts
import gateway as gw
from station import Station
from test_gateway import NODE, telemetry
from test_station import TANK, Clock, FakeSensors, controller


def answer(watering="same", ventilation="same", confidence=0.9):
    one = lambda choice: {"choice": choice, "confidence": confidence, "probabilities": {choice: confidence}}
    return {"watering": one(watering), "ventilation": one(ventilation)}


class FakeModel:
    def __init__(self):
        self.reply, self.asked = answer(), []

    def __call__(self, state):
        self.asked.append(state)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


class AdvisorTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.gateway = gw.Gateway(gw.Outbox(os.path.join(self.tmp.name, "o.db")), 30)
        self.gateway.mono = self.clock
        self.gateway.now = lambda: datetime(2026, 12, 6, tzinfo=timezone.utc)
        self.controller = controller(self.clock, default_mode="auto")
        self.station = Station(self.gateway, self.controller, FakeSensors(), TANK, 30)
        self.station.set_pots({NODE: {"plant": "Tomato", "name": "Somchai's pot"}})
        self.model, self.events, self.seq = FakeModel(), [], 0
        self.log = os.path.join(self.tmp.name, "ai.jsonl")
        self.advisor = ai.Advisor(self.gateway, self.station, self.model, {"interval_s": 600}, self.events.append, self.log)
        self.soil = 62

    def run_for(self, seconds):
        for _ in range(seconds):
            self.clock.t += 1
            if int(self.clock.t) % 5 == 0:
                self.seq += 1
                topic = f"smartflora/v1/{NODE}/telemetry"
                self.gateway.handle(topic, telemetry(seq=self.seq, readings={
                    "soil_moisture_pct": self.soil, "air_temp_c": 25.0, "air_humidity_pct": 60.0}))
            self.station.step()
            self.advisor.step()

    def records(self):
        with open(self.log, encoding="utf-8") as f:
            return [json.loads(line) for line in f]

    def test_first_question_waits_for_some_history_then_every_interval(self):
        self.run_for(ai.WARMUP_S - 1)
        self.assertEqual(self.model.asked, [])
        self.run_for(5)
        self.assertEqual(len(self.model.asked), 1)
        self.run_for(590)
        self.assertEqual(len(self.model.asked), 1)
        self.run_for(20)
        self.assertEqual(len(self.model.asked), 2)

    def test_closed_loop_more_water_starts_the_pump(self):
        self.run_for(ai.WARMUP_S - 5)
        self.assertFalse(self.controller.on["pump"])  # 62 % is above the normal switching point of 60
        self.model.reply = answer(watering="more")
        self.run_for(10)
        self.assertEqual(self.controller.advice(), {"pump": "more", "fan": "same"})
        self.assertTrue(self.controller.on["pump"])
        self.assertEqual(self.controller.snapshot()["ai_advice"], {
            "watering": "more", "ventilation": "same",
            "watering_confidence": 0.9, "ventilation_confidence": 0.9,
            "model": "gemini-decision-1", "at": "2026-12-06T00:00:00.000Z",
        })
        record = self.records()[0]
        self.assertEqual((record["switch_points"]["before"]["soil_below"], record["switch_points"]["after"]["soil_below"]),
                         (60, 65))
        self.assertIn("latency_ms", record)

    def test_an_unsure_answer_changes_nothing(self):
        self.model.reply = answer(watering="more", ventilation="more", confidence=0.5)
        self.run_for(ai.WARMUP_S + 10)
        self.assertEqual(self.controller.advice(), {"pump": "same", "fan": "same"})
        self.assertEqual(self.controller.snapshot()["ai_advice"]["watering"], "same")
        self.assertEqual(self.controller.snapshot()["ai_advice"]["ventilation"], "same")
        self.assertEqual(self.events, [])
        self.assertEqual(self.records()[0]["answers"]["watering"]["choice"], "more")

    def test_changes_are_reported_once_and_also_when_the_advice_runs_out(self):
        self.model.reply = answer(watering="less", confidence=0.82)
        self.run_for(ai.WARMUP_S + 10)
        self.run_for(600)  # asked again, same answer
        self.assertEqual(self.events, [{"kind": "ai_advice", "state": "raised", "watering": "less", "ventilation": "same",
                                        "watering_confidence": 0.82, "ventilation_confidence": 0.82}])
        self.model.reply = ConnectionError("no internet")
        self.run_for(1300)
        self.assertEqual(self.controller.advice(), {"pump": "same", "fan": "same"})
        self.assertNotIn("ai_advice", self.controller.snapshot())
        self.assertEqual(self.events[1:], [{"kind": "ai_advice", "state": "cleared", "watering": "same",
                                            "ventilation": "same"}])
        self.assertIn("no internet", self.records()[-1]["error"])

    def test_a_failed_call_is_retried_sooner(self):
        self.model.reply = TimeoutError("slow")
        self.run_for(ai.WARMUP_S + 5)
        self.run_for(ai.RETRY_S + 5)
        self.assertEqual(len(self.model.asked), 2)

    def test_not_asked_in_manual_mode_or_without_a_fresh_pot(self):
        self.station.set_mode("manual")
        self.run_for(ai.WARMUP_S + 60)
        self.assertEqual(self.model.asked, [])
        self.station.set_mode("auto")
        self.run_for(1)
        self.assertEqual(len(self.model.asked), 1)
        self.gateway.latest.clear()
        for _ in range(700):
            self.clock.t += 1
            self.advisor.step()
        self.assertEqual(len(self.model.asked), 1)

    def test_what_the_model_is_told(self):
        self.run_for(ai.WARMUP_S + 5)
        self.soil = 50
        self.run_for(600)
        state = self.model.asked[-1]
        pot = state["pots"][0]
        self.assertEqual((pot["plant"], pot["optimal_ranges"]["soil_moisture_pct"]), ("Tomato", [55, 75]))
        soil = pot["readings"]["soil_moisture_pct"]
        self.assertEqual((soil[0][1], soil[-1][1], soil[-1][0]), (62, 50, 0))
        self.assertGreater(soil[0][0], 10)
        self.assertGreater(state["pump_ran_seconds"], 0)  # soil at 50 made the pump run
        text = json.dumps(state)
        self.assertNotIn("Somchai", text)
        self.assertNotIn(NODE, text)

    def test_history_is_limited_to_an_hour(self):
        self.run_for(2 * ai.HISTORY_S)
        self.assertLessEqual(self.clock.t - self.advisor.samples[0]["at"], ai.HISTORY_S + ai.SAMPLE_S)

    def test_advice_goes_out_as_an_alert(self):
        alerter = alerts.Alerter(self.gateway, self.station)
        alerter.post({"kind": "ai_advice", "state": "raised", "watering": "more", "ventilation": "same"})
        alerter.step()
        frames = [f for f in self.gateway.outbox.batch()[1] if f["type"] == "alert"]
        self.assertEqual(frames[0]["payload"]["watering"], "more")

    def test_discord_text(self):
        text = alerts.describe({"kind": "ai_advice", "state": "raised", "watering": "more", "ventilation": "less",
                                "watering_confidence": 0.82}, {})
        self.assertEqual(text, "🤖 AI แนะนำ: รดน้ำมากกว่าปกติ (มั่นใจ 82%) · ระบายอากาศน้อยกว่าปกติ")
        self.assertIn("ตามปกติ", alerts.describe({"kind": "ai_advice", "state": "cleared"}, {}))


class BuildTest(unittest.TestCase):
    def test_off_without_section_station_or_key(self):
        cfg = {"ai": {}, "outbox_path": "/tmp/x/outbox.db"}
        with patch.dict(os.environ, {}, clear=True):
            self.assertIsNone(ai.build({}, None, object(), print))
            self.assertIsNone(ai.build(cfg, None, None, print))
            self.assertIsNone(ai.build(cfg, None, object(), print))


@unittest.skipUnless(find_spec("google.genai"), "google-genai is not installed")
class GeminiClientTest(unittest.TestCase):
    """The real SDK against a local stand-in for the API: what is sent, and how its answer is read."""

    def setUp(self):
        import threading
        from http.server import BaseHTTPRequestHandler, HTTPServer

        test = self
        self.seen, self.status = [], 200
        self.answers = {name: {"type": "choice", "choice": "more", "confidence": 0.8,
                               "probabilities": {"less": 0.05, "same": 0.15, "more": 0.8}} for name in ai.QUESTIONS}

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                test.seen.append((self.path, self.headers.get("x-goog-api-key"), body))
                reply = json.dumps({"answers": test.answers} if test.status == 200 else
                                   {"error": {"code": test.status, "message": "no"}}).encode()
                self.send_response(test.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(reply)))
                self.end_headers()
                self.wfile.write(reply)

            def log_message(self, *args):
                pass

        server = HTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.server_close)
        self.addCleanup(server.shutdown)
        env = patch.dict(os.environ, {"GOOGLE_GEMINI_BASE_URL": f"http://127.0.0.1:{server.server_port}"})
        env.start()
        self.addCleanup(env.stop)
        self.ask = ai.gemini("gemini-decision-1", "test-key", 5)

    def test_question_and_answer(self):
        answers = self.ask(ai.EXAMPLE)
        self.assertEqual(answers["watering"]["choice"], "more")
        self.assertEqual(answers["ventilation"]["probabilities"]["same"], 0.15)
        path, key, body = self.seen[0]
        self.assertEqual((path, key), ("/v1beta/decisions", "test-key"))
        self.assertIn("gemini-decision-1", body["model"])
        self.assertEqual(set(body["questions"]["watering"]["criteria"]), {"less", "same", "more"})
        self.assertIn("Tomato", json.dumps(body["input"]))

    def test_a_missing_answer_is_an_error(self):
        del self.answers["ventilation"]
        with self.assertRaises(ValueError):
            self.ask(ai.EXAMPLE)

    def test_a_refused_call_raises(self):
        self.status = 400
        with self.assertRaises(Exception):
            self.ask(ai.EXAMPLE)


if __name__ == "__main__":
    unittest.main()
