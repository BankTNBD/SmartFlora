import json
import os
import stat
import tempfile
import unittest
from pathlib import Path

import settings

CFG = {
    "gateway_id": "gw-0123456789ab",
    "mqtt": {"password": "secret"},
    "hardware": {"driver": "simulate"},
    "tank": {"empty_distance_cm": 40.0, "full_distance_cm": 8.0, "trig_pin": 21},
    "control": {"pump_max_on_s": 60, "pump_pulse_s": 10},
    "upload": {"telemetry_interval_s": 30},
}


class ValidateTest(unittest.TestCase):
    def test_a_valid_update_is_cleaned(self):
        clean, errors = settings.validate({"tank": {"water_temp_c": 28, "tds_factor": 1.234567}, "alerts": {"low_water_pct": 25.0}}, CFG)
        self.assertEqual(errors, {})
        self.assertEqual(clean, {"tank": {"water_temp_c": 28.0, "tds_factor": 1.2346}, "alerts": {"low_water_pct": 25}})

    def test_unknown_and_protected_settings_cannot_be_set(self):
        for section, key in (("tank", "trig_pin"), ("relays", "pump_pin"), ("control", "require_water_level"),
                             ("mqtt", "password"), ("discord", "bot_token"), ("hardware", "driver"), ("ui", "port"),
                             ("tank", "nope")):
            _, errors = settings.validate({section: {key: 1}}, CFG)
            self.assertIn(f"{section}.{key}", errors, f"{section}.{key}")

    def test_ai_settings_need_an_ai_section(self):
        _, errors = settings.validate({"ai": {"interval_s": 600}}, CFG)
        self.assertIn("ai.interval_s", errors)
        clean, errors = settings.validate({"ai": {"interval_s": 600}}, {**CFG, "ai": {}})
        self.assertEqual((clean, errors), ({"ai": {"interval_s": 600}}, {}))

    def test_types_and_ranges(self):
        bad = [("control", "pump_max_on_s", 301), ("control", "pump_max_on_s", 4), ("control", "pump_max_on_s", 60.5),
               ("control", "pump_max_on_s", "60"), ("control", "pump_max_on_s", True), ("control", "min_water_level_pct", 4),
               ("tank", "tds_factor", float("nan")), ("control", "default_mode", "dry"), ("alerts", "metrics", ["soil", "x"]),
               ("alerts", "metrics", "soil"), ("alerts", "metrics", ["soil", "soil"])]
        for section, key, v in bad:
            _, errors = settings.validate({section: {key: v}}, CFG)
            self.assertIn(f"{section}.{key}", errors, f"{section}.{key}={v!r}")
        clean, errors = settings.validate({"alerts": {"metrics": ["hum", "soil"]}, "control": {"default_mode": "auto"}}, CFG)
        self.assertEqual(errors, {})
        self.assertEqual(clean["alerts"]["metrics"], ["soil", "hum"])  # fixed order

    def test_the_pump_can_never_be_given_more_than_the_ceiling(self):
        clean, errors = settings.validate({"control": {"pump_max_on_s": 300}}, CFG)
        self.assertEqual((clean, errors), ({"control": {"pump_max_on_s": 300}}, {}))

    def test_rules_between_fields_use_the_values_that_would_apply(self):
        # empty/full: 40/8 in the config, so a full distance of 36 is too close to empty
        self.assertIn("tank.full_distance_cm", settings.validate({"tank": {"full_distance_cm": 36}}, CFG)[1])
        self.assertEqual(settings.validate({"tank": {"empty_distance_cm": 60, "full_distance_cm": 50}}, CFG)[1], {})
        self.assertIn("tank.full_distance_cm", settings.validate({"tank": {"empty_distance_cm": 30}}, {**CFG, "tank": {**CFG["tank"], "full_distance_cm": 28}})[1])
        # a pulse longer than the longest run
        self.assertIn("control.pump_pulse_s", settings.validate({"control": {"pump_pulse_s": 90}}, CFG)[1])
        self.assertEqual(settings.validate({"control": {"pump_pulse_s": 90, "pump_max_on_s": 120}}, CFG)[1], {})
        self.assertIn("alerts.tds_min_ppm", settings.validate({"alerts": {"tds_min_ppm": 2000}}, CFG)[1])  # high is 1500
        self.assertEqual(settings.validate({"alerts": {"tds_min_ppm": 2000, "tds_max_ppm": 0}}, CFG)[1], {})

    def test_nothing_is_applied_when_any_field_is_wrong(self):
        clean, errors = settings.validate({"tank": {"water_temp_c": 28}, "control": {"pump_max_on_s": 999}}, CFG)
        self.assertIn("control.pump_max_on_s", errors)

    def test_malformed_requests(self):
        for update in (None, [], "x", {"tank": 5}, {"tank": []}):
            self.assertTrue(settings.validate(update, CFG)[1], update)


class ApplyTest(unittest.TestCase):
    def test_overrides_lie_over_the_config_without_changing_it(self):
        out = settings.apply(CFG, {"tank": {"water_temp_c": 30.0}, "alerts": {"low_water_pct": 30}})
        self.assertEqual(out["tank"]["water_temp_c"], 30.0)
        self.assertEqual(out["tank"]["trig_pin"], 21)  # untouched keys stay
        self.assertEqual(out["alerts"], {"low_water_pct": 30})  # a section the TOML did not have
        self.assertNotIn("water_temp_c", CFG["tank"])
        self.assertNotIn("alerts", CFG)

    def test_ai_overrides_do_not_switch_the_ai_on(self):
        self.assertNotIn("ai", settings.apply(CFG, {"ai": {"interval_s": 600}}))

    def test_describe_gives_the_value_in_force_or_the_default(self):
        fields = {f"{f['section']}.{f['key']}": f for f in settings.describe(CFG)}
        self.assertEqual(fields["tank.empty_distance_cm"]["value"], 40.0)
        self.assertEqual(fields["control.pump_rest_s"]["value"], 120)  # not in the config: the default
        self.assertNotIn("ai.interval_s", fields)
        self.assertIn("ai.interval_s", {f"{f['section']}.{f['key']}" for f in settings.describe({**CFG, "ai": {}})})
        self.assertNotIn("trig_pin", json.dumps(settings.describe(CFG)))
        self.assertNotIn("secret", json.dumps(settings.describe(CFG)))


class FileTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.addCleanup(self.dir.cleanup)
        self.path = Path(self.dir.name) / "overrides.json"

    def test_overrides_sit_next_to_the_config(self):
        self.assertEqual(settings.overrides_path("/etc/smartflora/gateway.toml"), Path("/etc/smartflora/overrides.json"))

    def test_save_then_load(self):
        settings.save(self.path, {"tank": {"water_temp_c": 30.0}})
        self.assertEqual(settings.load_overrides(self.path, CFG), {"tank": {"water_temp_c": 30.0}})
        self.assertEqual(stat.S_IMODE(os.stat(self.path).st_mode), 0o600)

    def test_the_previous_file_is_kept_as_a_backup(self):
        settings.save(self.path, {"tank": {"water_temp_c": 30.0}})
        settings.save(self.path, {"tank": {"water_temp_c": 31.0}})
        backup = self.path.with_name("overrides.json.bak")
        self.assertEqual(json.loads(backup.read_text()), {"tank": {"water_temp_c": 30.0}})
        self.assertEqual([p.name for p in Path(self.dir.name).iterdir() if p.name.startswith(".overrides-")], [])  # no temp left

    def test_merge_keeps_what_was_saved_before(self):
        old = {"tank": {"water_temp_c": 30.0}, "alerts": {"hold_s": 90}}
        self.assertEqual(settings.merge(old, {"tank": {"tds_factor": 1.1}}),
                         {"tank": {"water_temp_c": 30.0, "tds_factor": 1.1}, "alerts": {"hold_s": 90}})
        self.assertEqual(old["tank"], {"water_temp_c": 30.0})

    def test_a_missing_or_damaged_file_leaves_the_config_alone(self):
        self.assertEqual(settings.load_overrides(self.path, CFG), {})
        self.path.write_text("{not json")
        self.assertEqual(settings.load_overrides(self.path, CFG), {})
        self.path.write_text("[1, 2]")
        self.assertEqual(settings.load_overrides(self.path, CFG), {})

    def test_a_file_with_one_bad_entry_is_ignored_whole(self):
        self.path.write_text(json.dumps({"tank": {"water_temp_c": 30.0}, "control": {"pump_max_on_s": 99999}}))
        self.assertEqual(settings.load_overrides(self.path, CFG), {})

    def test_a_file_that_was_edited_to_set_a_protected_value_is_ignored(self):
        self.path.write_text(json.dumps({"control": {"require_water_level": False}}))
        self.assertEqual(settings.load_overrides(self.path, CFG), {})


if __name__ == "__main__":
    unittest.main()
