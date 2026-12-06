import contextlib
import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import ai
import ai_eval as e

MODEL = ai.DEFAULTS["model"]


def answer(watering="same", ventilation="same", confidence=0.9):
    return {q: {"choice": c, "confidence": confidence, "probabilities": {c: confidence}}
            for q, c in (("watering", watering), ("ventilation", ventilation))}


def quiet(folder, *args):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = e.main([*args, "--dir", str(folder)])
    return code, out.getvalue()


def fill(folder, labels):
    """labels: {case id: (watering, ventilation)} typed into labels.csv."""
    rows = e.read_sheet(folder / "labels.csv")
    for case_id, (watering, ventilation) in labels.items():
        rows[case_id].update(watering=watering, ventilation=ventilation)
    e.write_sheet(folder / "labels.csv", e.load_cases(folder), rows)


class Folder(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name)

    def make(self, n=4):
        quiet(self.dir, "cases", "--designed", str(n))
        return e.load_cases(self.dir)

    def run_model(self, ask, rounds=1):
        said, slept = [], []
        ticks = iter(range(10**6))
        ok = e.run(self.dir, ask, MODEL, rounds, say=said.append, sleep=slept.append, clock=lambda: next(ticks) / 2)
        return ok, said, slept

    def evaluate(self, min_confidence=0.6):
        labels, _ = e.labels_of(e.read_sheet(self.dir / "labels.csv"))
        return e.evaluate(e.load_cases(self.dir), labels, e.load_results(self.dir), MODEL, min_confidence)


class Designed(unittest.TestCase):
    def test_the_same_states_every_time_in_the_gateways_form(self):
        states = e.designed_states()
        self.assertEqual(states, e.designed_states())
        self.assertEqual(len({e.fingerprint(s) for s in states}), e.DESIGNED)
        self.assertEqual(set(states[0]), set(ai.EXAMPLE))
        self.assertEqual(set(states[0]["pots"][0]), set(ai.EXAMPLE["pots"][0]))
        for s in states:
            readings = s["pots"][0]["readings"]
            self.assertEqual(set(readings), set(ai.READINGS))
            self.assertEqual([m for m, _ in readings["soil_moisture_pct"]], list(range(60, -1, -5)))
            self.assertEqual(s["minutes_covered"], 60)
            for field in ("soil_moisture_pct", "air_humidity_pct"):
                self.assertTrue(all(0 <= v <= 100 for _, v in readings[field]))

    def test_they_cover_dry_and_wet_hot_and_cool(self):
        places = {"soil_moisture_pct": [], "air_temp_c": []}
        for s in e.designed_states():
            pot = s["pots"][0]
            for field, found in places.items():
                low, high = pot["optimal_ranges"][field]
                value = pot["readings"][field][-1][1]
                found.append("below" if value < low else "above" if value > high else "inside")
        for found in places.values():
            for place in ("below", "inside", "above"):
                self.assertGreaterEqual(found.count(place), 5)


class Cases(Folder):
    def test_sheet_shows_the_readings_with_empty_labels(self):
        self.make()
        with open(self.dir / "labels.csv", encoding="utf-8-sig", newline="") as f:
            rows = list(csv.DictReader(f))
        self.assertEqual([r["case"] for r in rows], ["D01", "D02", "D03", "D04"])
        self.assertEqual((rows[0]["watering"], rows[0]["ventilation"]), ("", ""))
        self.assertEqual(rows[0]["ความชื้นดิน %"].count("→"), 2)
        self.assertIn("เหมาะ", rows[0]["ความชื้นดิน %"])

    def test_making_cases_again_keeps_the_labels(self):
        self.make()
        fill(self.dir, {"D02": ("more", "l")})
        _, text = quiet(self.dir, "cases", "--designed", "4")
        self.assertIn("0 cases added, 4 in all", text)
        self.assertEqual(e.labels_of(e.read_sheet(self.dir / "labels.csv")),
                         ({"D02": {"watering": "more", "ventilation": "less"}}, 3))

    def test_real_cases_from_a_decision_log(self):
        self.make()
        fill(self.dir, {"D01": ("same", "same")})
        log = self.dir / "ai_decisions.jsonl"
        states = [{**ai.EXAMPLE, "local_time": f"{h:02d}:00"} for h in range(10)]
        lines = [json.dumps({"state": s}) for s in states] + ["{broken", json.dumps({"state": {"pots": []}})]
        log.write_text("\n".join(lines + lines[:3]) + "\n", encoding="utf-8")
        _, text = quiet(self.dir, "cases", "--log", str(log), "--real", "4")
        self.assertIn("4 cases added, 8 in all", text)
        real = [c for c in e.load_cases(self.dir) if c["source"] == "real"]
        self.assertEqual([c["id"] for c in real], ["R01", "R02", "R03", "R04"])
        self.assertEqual([real[0]["state"]["local_time"], real[-1]["state"]["local_time"]], ["00:00", "09:00"])
        self.assertIn("D01", e.labels_of(e.read_sheet(self.dir / "labels.csv"))[0])

    def test_several_pots_share_a_row(self):
        pot = ai.EXAMPLE["pots"][0]
        row = e.sheet_row({"id": "R01", "source": "real", "state": {**ai.EXAMPLE, "pots": [pot, {**pot, "pot": 2}]}})
        self.assertEqual(row["พืช"], "[1] Tomato ; [2] Tomato")
        self.assertEqual(row["แสง lux"], "[1] - ; [2] -")

    def test_label_words(self):
        rows = {"D01": {"watering": " M ", "ventilation": "น้อยลง"}, "D02": {"watering": "same", "ventilation": ""}}
        self.assertEqual(e.labels_of(rows), ({"D01": {"watering": "more", "ventilation": "less"}}, 1))
        with self.assertRaisesRegex(ValueError, "D03 watering: 'yes'"):
            e.labels_of({"D03": {"watering": "yes", "ventilation": "same"}})


class Run(Folder):
    def test_only_labelled_cases_are_asked_and_only_once(self):
        cases = self.make()
        fill(self.dir, {"D01": ("more", "same"), "D03": ("same", "same")})
        asked = []
        ok, _, slept = self.run_model(lambda s: asked.append(s) or answer())
        self.assertTrue(ok)
        self.assertEqual(asked, [cases[0]["state"], cases[2]["state"]])
        self.assertEqual(slept, [2.0])
        self.run_model(lambda s: self.fail("asked again"))
        self.run_model(lambda s: asked.append(s) or answer(), rounds=3)
        self.assertEqual(len(asked), 6)

    def test_a_failed_call_is_tried_again(self):
        self.make()
        fill(self.dir, {"D01": ("same", "same")})
        replies = iter([RuntimeError("429 quota"), answer()])

        def ask(state):
            reply = next(replies)
            if isinstance(reply, Exception):
                raise reply
            return reply

        ok, said, slept = self.run_model(ask)
        self.assertTrue(ok)
        self.assertEqual(slept, [e.RETRY_WAIT_S])
        self.assertIn("429 quota", "".join(said))
        result = self.evaluate()
        self.assertEqual((result["cases"], result["failed_calls"], len(result["latency_ms"])), (1, 1, 1))

    def test_gives_up_when_every_call_fails(self):
        self.make()
        fill(self.dir, {f"D0{i}": ("same", "same") for i in range(1, 5)})
        calls = []

        def ask(state):
            calls.append(state)
            raise RuntimeError("API key not valid")

        ok, said, _ = self.run_model(ask)
        self.assertFalse(ok)
        self.assertEqual(len(calls), e.ATTEMPTS * e.GIVE_UP_AFTER)
        self.assertIn("stopping", said[-1])


class Evaluate(Folder):
    def setUp(self):
        super().setUp()
        self.cases = self.make()
        fill(self.dir, {"D01": ("more", "same"), "D02": ("more", "same"), "D03": ("less", "same"),
                        "D04": ("same", "more")})
        self.of = {e.fingerprint(c["state"]): c["id"] for c in self.cases}
        self.said = {"D01": answer("more"), "D02": answer("more", confidence=0.5), "D03": answer("more"),
                     "D04": answer("same", "more")}

    def ask(self, state):
        return self.said[self.of[e.fingerprint(state)]]

    def test_numbers_per_question(self):
        self.run_model(self.ask)
        w = self.evaluate()["questions"]["watering"]
        self.assertEqual((w["n"], w["right"], w["right_applied"], w["right_baseline"]), (4, 3, 2, 1))
        self.assertEqual((w["opposite"], w["sure"], w["right_sure"]), (1, 3, 2))
        self.assertAlmostEqual(w["confidence_right"], (0.9 + 0.5 + 0.9) / 3)
        self.assertAlmostEqual(w["confidence_wrong"], 0.9)
        self.assertEqual(w["confusion"]["less"], {"less": 0, "same": 0, "more": 1})
        self.assertEqual(w["mismatches"], [("D03", "less", "more", 0.9)])
        v = self.evaluate()["questions"]["ventilation"]
        self.assertEqual((v["right"], v["right_baseline"]), (4, 3))

    def test_rounds_show_the_variation(self):
        self.run_model(self.ask)
        self.said["D01"] = answer("same")
        self.run_model(self.ask, rounds=2)
        result = self.evaluate()
        w = result["questions"]["watering"]
        self.assertEqual((result["rounds"], w["by_round"], w["right"]), (2, [75.0, 50.0], 3))
        self.assertEqual((w["repeated"], w["stable"]), (4, 3))
        self.assertEqual(result["latency_ms"], [500] * 8)

    def test_an_unfinished_round_is_not_compared(self):
        self.run_model(self.ask)
        labels, _ = e.labels_of(e.read_sheet(self.dir / "labels.csv"))
        results = e.load_results(self.dir)
        results.append({**results[0], "round": 2})
        w = e.evaluate(self.cases, labels, results, MODEL, 0.6)["questions"]["watering"]
        self.assertEqual((len(w["by_round"]), w["repeated"]), (1, 1))

    def test_a_changed_case_or_another_model_needs_new_answers(self):
        self.run_model(self.ask)
        labels, _ = e.labels_of(e.read_sheet(self.dir / "labels.csv"))
        results = e.load_results(self.dir)
        self.assertEqual(e.evaluate(self.cases, labels, results, "another-model", 0.6)["cases"], 0)
        changed = [{**c, "state": {**c["state"], "local_time": "23:59"}} for c in self.cases]
        self.assertEqual(e.evaluate(changed, labels, results, MODEL, 0.6)["cases"], 0)

    def test_command_line(self):
        with mock.patch.dict("os.environ", {"GEMINI_API_KEY": "test-key"}), \
                mock.patch.object(ai, "gemini", lambda model, key, timeout: self.ask):
            code, text = quiet(self.dir, "run", "--pause", "0")
        self.assertEqual(code, 0)
        self.assertIn("accuracy, the model's choice             75.0 %  (3/4)", text)
        code, again = quiet(self.dir, "report", "--min-confidence", "0.4")
        self.assertEqual(code, 0)
        self.assertIn("accuracy as applied (sure >= 0.4)       75.0 %  (3/4)", again)
        self.assertEqual((self.dir / "report.txt").read_text(encoding="utf-8").strip(), again.strip())

    def test_report_before_any_answer(self):
        code, text = quiet(self.dir, "report")
        self.assertEqual(code, 1)
        self.assertIn("Nothing to report", text)


class Interval(unittest.TestCase):
    def test_wilson(self):
        low, high = e.wilson(32, 40)
        self.assertAlmostEqual(low, 65.2, places=1)
        self.assertAlmostEqual(high, 89.5, places=1)
        self.assertEqual(round(e.wilson(10, 10)[1]), 100)


if __name__ == "__main__":
    unittest.main()
