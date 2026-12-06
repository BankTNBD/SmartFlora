import contextlib
import io
import json
import tempfile
import unittest
from datetime import datetime, timedelta, timezone

import link_metrics as m

NODE = "node-a4cf12b07e10"
T0 = datetime(2026, 12, 5, 22, 0, 0, tzinfo=timezone(timedelta(hours=7)))


def line(at, kind, payload, node=NODE):
    """One line as `mosquitto_sub -F '%I %t %p'` writes it; `at` is in seconds after T0."""
    stamp = (T0 + timedelta(seconds=at)).strftime("%Y-%m-%dT%H:%M:%S%z")
    return f"{stamp} smartflora/v1/{node}/{kind} {json.dumps({'node_id': node, **payload}, separators=(',', ':'))}\n"


def sample(seq, boot=1, at=None, uptime=None, node=NODE):
    uptime = 2 + 5 * seq if uptime is None else uptime
    payload = {"boot": boot, "seq": seq, "uptime_s": uptime, "readings": {}, "faults": []}
    return line(5 * seq if at is None else at, "telemetry", payload, node)


def online(at, uptime, reason="power_on", rssi=-60):
    return line(at, "status", {"state": "online", "uptime_s": uptime, "rssi_dbm": rssi,
                               "free_heap_bytes": 200000, "reset_reason": reason})


def metrics(lines, **kw):
    return m.analyse(lines, **kw)["nodes"][NODE]


class ParseLine(unittest.TestCase):
    def test_reads_time_node_and_payload(self):
        time, node, kind, payload = m.parse_line(sample(3))
        self.assertEqual((node, kind, payload["seq"]), (NODE, "telemetry", 3))
        self.assertEqual(time, T0 + timedelta(seconds=15))

    def test_rejects_other_lines(self):
        for text in ["", "Connection error: Connection Refused", sample(1)[:40],
                     sample(1).replace("/telemetry", "/image"), sample(1).replace('"seq":1', '"seq":"1"')]:
            self.assertIsNone(m.parse_line(text), text)

    def test_unreadable_lines_are_counted_and_blank_ones_ignored(self):
        result = m.analyse([sample(0), "garbage\n", "\n", sample(1)])
        self.assertEqual(result["unreadable"], 1)


class Delivery(unittest.TestCase):
    def test_nothing_lost(self):
        r = metrics([sample(s) for s in range(100)])
        self.assertEqual((r["delivered"], r["expected"], r["pdr"], r["longest_loss"]), (100, 100, 100.0, 0))
        self.assertEqual((r["availability"], r["gaps"], r["resets"]), (100.0, [], 0))

    def test_missing_numbers_are_losses(self):
        r = metrics([sample(s) for s in range(100) if s not in (10, 50, 51, 52, 53, 54)])
        self.assertEqual((r["delivered"], r["expected"], r["longest_loss"]), (94, 100, 5))
        self.assertAlmostEqual(r["pdr"], 94.0)

    def test_a_log_that_starts_mid_boot_counts_from_its_first_sample(self):
        r = metrics([sample(s) for s in range(500, 600)])
        self.assertEqual((r["expected"], r["pdr"], r["pdr_with_restarts"]), (100, 100.0, 100.0))

    def test_duplicates_and_late_copies_count_once(self):
        lines = [sample(0), sample(2), sample(1, at=11), sample(2, at=12), sample(3)]
        r = metrics(lines)
        self.assertEqual((r["delivered"], r["expected"], r["duplicates"]), (4, 4, 1))

    def test_samples_that_waited_in_the_node_are_counted(self):
        def waited(seq, at, age):
            return line(at, "telemetry", {"boot": 1, "seq": seq, "uptime_s": 2 + 5 * seq, "age_s": age})

        # sample 1 is sent again while the gateway is down; 1 to 3 get through together at t=100
        lines = [waited(0, 0, 0), waited(1, 5, 0), waited(1, 100, 95), waited(2, 100, 90), waited(3, 101, 86),
                 waited(4, 102, 82), waited(5, 103, 3)]
        result = metrics(lines)
        self.assertEqual((result["delivered"], result["expected"], result["duplicates"]), (6, 6, 1))
        self.assertEqual((result["late"], result["longest_delay_s"]), (3, 90))  # 1 arrived in time the first time
        self.assertIn("delivered late           3 samples", m.report(m.analyse(lines)))

    def test_nodes_are_counted_separately(self):
        other = "node-bbbbbbbbbbbb"
        lines = [sample(s) for s in range(10)] + [sample(s, node=other) for s in range(0, 10, 2)]
        nodes = m.analyse(lines)["nodes"]
        self.assertEqual((nodes[NODE]["pdr"], nodes[other]["expected"], nodes[other]["delivered"]), (100.0, 9, 5))

    def test_ratio_per_whole_hour(self):
        # 2.5 hours; every tenth sample of the second hour is lost
        r = metrics([sample(s) for s in range(1801) if not (720 <= s < 1440 and s % 10 == 5)])
        self.assertEqual(len(r["hourly"]), 2)
        self.assertEqual(r["hourly"][0], 100.0)
        self.assertAlmostEqual(r["hourly"][1], 90.0)


class Resets(unittest.TestCase):
    def lines(self):
        before = [sample(s) for s in range(100)]  # last one at 495 s
        # reset at about 500 s: the new boot's first sample to arrive is number 3
        after = [sample(s, boot=2, at=500 + 5 * s) for s in range(3, 50)]
        return before + [online(515, 17, "watchdog", -71)] + after

    def test_reset_with_its_reason(self):
        r = metrics(self.lines())
        self.assertEqual((r["resets"], r["reset_reasons"]), (1, ["watchdog"]))

    def test_samples_before_the_first_one_after_a_reset_are_reported_apart(self):
        r = metrics(self.lines())
        self.assertEqual((r["pdr"], r["lost_before_first"]), (100.0, 3))
        self.assertAlmostEqual(r["pdr_with_restarts"], 100 * 147 / 150)

    def test_gap_across_a_reset(self):
        r = metrics(self.lines())
        self.assertEqual([(length, reset) for _, length, reset in r["gaps"]], [(20.0, True)])
        self.assertAlmostEqual(r["availability"], 100 * (1 - 15 / 745))

    def test_boot_counter_gives_resets_that_delivered_nothing(self):
        r = metrics([sample(0, boot=4), sample(1, boot=4), sample(0, boot=7, at=60)])
        self.assertEqual((r["resets"], r["reset_reasons"]), (3, ["unknown"]))

    def test_boot_counter_going_back(self):
        r = metrics([sample(0, boot=9), sample(1, boot=9), sample(0, boot=1, at=60)])
        self.assertEqual((r["resets"], r["boot_counter_went_back"]), (1, True))

    def test_longest_run_without_a_reset(self):
        r = metrics(self.lines())
        self.assertEqual((r["longest_run_s"], r["longest_run_uptime_s"]), (495.0, 497))


class Availability(unittest.TestCase):
    def test_outage_in_the_middle(self):
        r = metrics([sample(s) for s in range(200) if not 50 <= s < 110])  # silent from 245 s to 550 s
        self.assertEqual([(length, reset) for _, length, reset in r["gaps"]], [(305.0, False)])
        self.assertAlmostEqual(r["availability"], 100 * (1 - 300 / 995))

    def test_silence_up_to_the_end_of_the_log(self):
        lines = [sample(s) for s in range(20)] + [line(395, "status", {"state": "offline"})]
        r = metrics(lines)
        self.assertEqual([(length, reset) for _, length, reset in r["gaps"]], [(300.0, None)])
        self.assertEqual((r["pdr"], r["offline"]), (100.0, 1))

    def test_end_option_measures_silence_up_to_then(self):
        r = metrics([sample(s) for s in range(20)], end=T0 + timedelta(seconds=1095))
        self.assertEqual(r["window_s"], 1095.0)
        self.assertEqual(r["down_s"], 995.0)

    def test_start_option_drops_earlier_lines(self):
        r = metrics([sample(s) for s in range(100)], start=T0 + timedelta(seconds=250))
        self.assertEqual((r["delivered"], r["window_s"]), (50, 245.0))

    def test_replayed_retained_status_is_ignored(self):
        lines = [line(0, "status", {"state": "offline"}), online(0, 9999)] + [sample(s) for s in range(10)]
        r = metrics(lines)
        self.assertEqual((r["offline"], r["rssi"]), (0, []))


class CommandLine(unittest.TestCase):
    def run_main(self, lines, *args):
        with tempfile.NamedTemporaryFile("w", suffix=".log") as f:
            f.writelines(lines)
            f.flush()
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = m.main([f.name, *args])
        return code, out.getvalue()

    def test_report(self):
        code, text = self.run_main([sample(s) for s in range(100) if s != 7])
        self.assertEqual(code, 0)
        self.assertIn("99.00 %  (99 of 100 samples", text)
        self.assertIn("less than an hour logged", text)

    def test_start_time_with_offset(self):
        code, text = self.run_main([sample(s) for s in range(100)], "--start", "2026-12-05T22:04:10+07:00")
        self.assertIn("(50 of 50 samples", text)

    def test_empty_log(self):
        code, text = self.run_main(["nothing here\n"])
        self.assertEqual(code, 1)
        self.assertIn("No telemetry", text)


if __name__ == "__main__":
    unittest.main()
