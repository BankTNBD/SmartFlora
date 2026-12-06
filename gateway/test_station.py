import os
import tempfile
import time
import unittest
import warnings
from datetime import datetime, timedelta, timezone
from importlib.util import find_spec
from unittest.mock import patch

import gateway as gw
import hardware
from control import Climate, Controller, climate, pot_range
from hardware import SensorError, SimulatedRelays, level_from_distance, read_tank, tds_from_voltage
from station import Station
from test_gateway import NODE, SAFETY_TOPIC, FakeDb, FakeSink, switches, telemetry

TANK = {"empty_distance_cm": 40.0, "full_distance_cm": 8.0, "sample_interval_s": 5}
CFG = {"default_mode": "manual", "min_water_level_pct": 10, "pump_max_on_s": 60, "pump_pulse_s": 10, "pump_rest_s": 120}


class Clock:
    def __init__(self):
        self.t = 1000.0

    def __call__(self):
        return self.t


def controller(clock, level=50, relays=None, **cfg):
    c = Controller(relays or SimulatedRelays(), {**CFG, **cfg}, mono=clock)
    if level is not None:
        c.set_level(level)
    return c


class BrokenRelays(SimulatedRelays):
    def set(self, actuator, on):
        if on:
            raise OSError("relay board gone")
        super().set(actuator, on)


class TankMathTest(unittest.TestCase):
    def test_level_from_distance(self):
        self.assertEqual(level_from_distance(40, 40, 8), 0)
        self.assertEqual(level_from_distance(8, 40, 8), 100)
        self.assertEqual(level_from_distance(24, 40, 8), 50)
        self.assertEqual(level_from_distance(3, 40, 8), 100)  # overfull clamps
        self.assertEqual(level_from_distance(55, 40, 8), 0)
        with self.assertRaises(ValueError):
            level_from_distance(10, 8, 40)

    def test_tds_from_voltage(self):
        self.assertEqual(tds_from_voltage(0), 0)
        self.assertAlmostEqual(tds_from_voltage(1.0), 367, delta=2)
        self.assertLess(tds_from_voltage(1.0, water_temp_c=35), tds_from_voltage(1.0))  # warmer water conducts more
        self.assertAlmostEqual(tds_from_voltage(1.0, factor=2), tds_from_voltage(1.0) * 2, delta=1)

    def test_failed_sensors_read_null_and_are_listed(self):
        class Dead:
            def distance_cm(self):
                raise SensorError("no_response")

            def tds_volts(self):
                raise SensorError("disconnected")

        readings, faults = read_tank(Dead(), TANK)
        self.assertEqual(readings, {"water_distance_cm": None, "water_level_pct": None, "water_tds_ppm": None})
        self.assertEqual(faults, [{"sensor": "ultrasonic", "code": "no_response"}, {"sensor": "tds", "code": "disconnected"}])

    def test_impossible_distance_is_out_of_range(self):
        class Odd:
            def distance_cm(self):
                return 1.0

            def tds_volts(self):
                return 0.5

        readings, faults = read_tank(Odd(), TANK)
        self.assertIsNone(readings["water_level_pct"])
        self.assertEqual(faults, [{"sensor": "ultrasonic", "code": "out_of_range"}])


@unittest.skipUnless(find_spec("gpiozero") and find_spec("smbus2") and find_spec("fcntl"), "needs gpiozero, smbus2 and fcntl")
@patch.object(hardware, "ECHO_TIMEOUT_S", 0.3)
@patch("smbus2.SMBus")
class UltrasonicTest(unittest.TestCase):
    """The real PiSensors on gpiozero's mock pins."""

    def sensors(self, echoing):
        from gpiozero import Device
        from gpiozero.pins.mock import MockFactory, MockTriggerPin

        self.addCleanup(setattr, Device, "pin_factory", Device.pin_factory)
        Device.pin_factory = factory = MockFactory()
        echo = factory.pin(24)
        extra = {"pin_class": MockTriggerPin, "echo_pin": echo, "echo_time": 0.003} if echoing else {}
        self.trigger = factory.pin(23, **extra)
        quiet = warnings.catch_warnings()  # gpiozero warns about every missing echo
        quiet.__enter__()
        self.addCleanup(quiet.__exit__, None, None, None)
        warnings.simplefilter("ignore")
        sensors = hardware.PiSensors({})
        self.addCleanup(sensors.close)
        return sensors

    def test_a_sensor_that_never_answers_does_not_block(self, bus):
        sensors = self.sensors(echoing=False)
        started = time.monotonic()
        with self.assertRaises(SensorError) as caught:
            sensors.distance_cm()
        self.assertEqual(caught.exception.code, "no_response")
        self.assertLess(time.monotonic() - started, 1)

    def test_a_sensor_that_goes_silent_is_not_read_from_old_echoes(self, bus):
        sensors = self.sensors(echoing=True)
        self.assertGreater(sensors.distance_cm(), 2)
        self.trigger._echo = lambda: None  # unplugged
        time.sleep(0.8)
        with self.assertRaises(SensorError) as caught:
            sensors.distance_cm()
        self.assertEqual(caught.exception.code, "no_response")


class ManualTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()

    def test_starts_with_everything_off(self):
        relays = SimulatedRelays()
        relays.state = {"pump": True, "fan": True}
        controller(self.clock, relays=relays)
        self.assertEqual(relays.state, {"pump": False, "fan": False})

    def test_user_switches_actuators(self):
        c = controller(self.clock)
        self.assertIsNone(c.command("fan", True))
        self.assertIsNone(c.command("pump", True))
        self.assertEqual(c.relays.state, {"pump": True, "fan": True})
        self.assertEqual(c.snapshot(), {"mode": "manual", "pump": "on", "fan": "on"})

    def test_expired_and_auto_mode_commands_are_rejected(self):
        c = controller(self.clock)
        self.assertEqual(c.command("pump", True, expired=True), "expired")
        c.set_mode("auto")
        self.assertEqual(c.command("fan", True), "not_manual_mode")
        self.assertEqual(c.relays.state, {"pump": False, "fan": False})

    def test_pump_refuses_a_low_or_unknown_tank_but_can_be_switched_off(self):
        for level in (5, None):
            c = controller(self.clock, level=level)
            self.assertEqual(c.command("pump", True), "low_water")
            self.assertFalse(c.relays.state["pump"])
            self.assertIsNone(c.command("pump", False))
            self.assertIsNone(c.command("fan", True))

    def test_level_requirement_can_be_turned_off(self):
        c = controller(self.clock, level=None, require_water_level=False)
        self.assertIsNone(c.command("pump", True))

    def test_pump_stops_when_the_tank_runs_low(self):
        c = controller(self.clock)
        c.command("pump", True)
        c.set_level(9)
        c.tick()
        self.assertFalse(c.relays.state["pump"])
        self.assertEqual(c.snapshot()["pump_reason"], "low_water")

    def test_pump_stops_when_the_level_goes_stale(self):
        c = controller(self.clock)
        c.command("pump", True)
        self.clock.t += 31
        c.tick()
        self.assertFalse(c.relays.state["pump"])

    def test_pump_has_a_longest_run(self):
        c = controller(self.clock)
        c.command("pump", True)
        for _ in range(61):
            self.clock.t += 1
            c.set_level(50)
            c.tick()
        self.assertFalse(c.relays.state["pump"])
        self.assertEqual(c.snapshot()["pump_reason"], "max_runtime")

    def test_a_relay_that_fails_is_reported(self):
        c = controller(self.clock, relays=BrokenRelays())
        self.assertEqual(c.command("fan", True), "actuator_fault")
        self.assertEqual(c.snapshot()["fan"], "off")

    def test_changing_mode_switches_everything_off(self):
        c = controller(self.clock)
        c.command("pump", True)
        c.command("fan", True)
        c.set_mode("auto")
        self.assertEqual(c.relays.state, {"pump": False, "fan": False})


DRY = Climate(soil=40, soil_low=55, temp=25, temp_high=30, hum=50, hum_high=75)
FINE = Climate(soil=70, soil_low=55, temp=25, temp_high=30, hum=50, hum_high=75)


class AutoTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = controller(self.clock, default_mode="auto")

    def run_for(self, seconds, c):
        for _ in range(seconds):
            self.clock.t += 1
            self.c.set_level(50)
            self.c.tick(c)

    def test_pump_waters_in_pulses_with_a_rest_between(self):
        self.c.tick(DRY)
        self.assertTrue(self.c.relays.state["pump"])
        self.run_for(10, DRY)
        self.assertFalse(self.c.relays.state["pump"])  # after the pulse
        self.run_for(100, DRY)
        self.assertFalse(self.c.relays.state["pump"])  # still resting, although the soil reads dry
        self.run_for(25, DRY)
        self.assertTrue(self.c.relays.state["pump"])  # rested for 120 s: waters again

    def test_pump_threshold_is_the_lower_bound_plus_five(self):
        self.c.tick(Climate(soil=60, soil_low=55))
        self.assertFalse(self.c.relays.state["pump"])
        self.c.tick(Climate(soil=59.9, soil_low=55))
        self.assertTrue(self.c.relays.state["pump"])

    def test_no_pumping_from_an_empty_tank_or_without_soil_data(self):
        self.c.set_level(5)
        self.c.tick(DRY)
        self.assertFalse(self.c.relays.state["pump"])
        self.assertEqual(self.c.snapshot()["pump_reason"], "low_water")
        self.c.set_level(50)
        self.c.tick(Climate())
        self.assertFalse(self.c.relays.state["pump"])

    def test_fan_follows_temperature_and_humidity_with_hysteresis(self):
        hot = Climate(temp=29.5, temp_high=30, hum=50, hum_high=75)
        self.c.tick(hot)
        self.assertTrue(self.c.relays.state["fan"])
        self.run_for(31, Climate(temp=28.8, temp_high=30, hum=50, hum_high=75))
        self.assertTrue(self.c.relays.state["fan"])  # within the hysteresis
        self.run_for(1, Climate(temp=28.4, temp_high=30, hum=50, hum_high=75))
        self.assertFalse(self.c.relays.state["fan"])
        self.run_for(31, Climate(temp=20, temp_high=30, hum=73, hum_high=75))
        self.assertTrue(self.c.relays.state["fan"])  # too humid

    def test_fan_is_not_toggled_rapidly(self):
        self.c.tick(Climate(temp=35, temp_high=30))
        self.run_for(5, FINE)
        self.assertTrue(self.c.relays.state["fan"])
        self.run_for(30, FINE)
        self.assertFalse(self.c.relays.state["fan"])

    def test_fan_stops_at_once_without_data(self):
        self.c.tick(Climate(temp=35, temp_high=30))
        self.c.tick(Climate())
        self.assertFalse(self.c.relays.state["fan"])


class AdviceTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.c = controller(self.clock, default_mode="auto")

    def pumps_at(self, soil, advice, low=55, high=75):
        c = controller(self.clock, default_mode="auto")
        c.advise(advice, "same", 600)
        c.tick(Climate(soil=soil, soil_low=low, soil_high=high))
        return c.relays.state["pump"]

    def test_watering_advice_moves_the_pump_threshold(self):
        self.assertEqual([self.pumps_at(57, a) for a in ("less", "same", "more")], [False, True, True])
        self.assertEqual([self.pumps_at(63, a) for a in ("less", "same", "more")], [False, False, True])
        self.assertTrue(self.pumps_at(54, "less"))  # below the optimal range it still waters

    def test_more_water_never_aims_above_the_middle_of_a_narrow_range(self):
        self.assertFalse(self.pumps_at(62, "more", low=55, high=67))  # middle: 61
        self.assertTrue(self.pumps_at(60.5, "more", low=55, high=67))
        self.assertTrue(self.pumps_at(59.5, "more", low=55, high=57))  # a range narrower than the normal margin

    def test_ventilation_advice_moves_the_fan_thresholds(self):
        warm = Climate(temp=27.5, temp_high=30, hum=60, hum_high=75)
        self.c.tick(warm)
        self.assertFalse(self.c.relays.state["fan"])
        self.c.advise("same", "more", 600)
        self.c.tick(warm)
        self.assertTrue(self.c.relays.state["fan"])
        self.c.set_mode("manual")
        self.c.set_mode("auto")
        self.c.advise("same", "less", 600)
        self.c.tick(Climate(temp=29.8, temp_high=30, hum=74, hum_high=75))
        self.assertFalse(self.c.relays.state["fan"])

    def test_advice_runs_out(self):
        self.c.advise("more", "less", 100)
        self.assertEqual(self.c.advice(), {"pump": "more", "fan": "less"})
        self.clock.t += 100
        self.assertEqual(self.c.advice(), {"pump": "same", "fan": "same"})
        self.c.set_level(50)
        self.c.tick(Climate(soil=63, soil_low=55, soil_high=75))
        self.assertFalse(self.c.relays.state["pump"])

    def test_safety_rules_outrank_the_advice(self):
        self.c.advise("more", "same", 10_000)
        self.c.set_level(5)
        self.c.tick(DRY)
        self.assertFalse(self.c.relays.state["pump"])
        self.assertEqual(self.c.snapshot()["pump_reason"], "low_water")

    def test_advice_does_not_switch_anything_in_manual_mode(self):
        c = controller(self.clock)
        c.advise("more", "more", 600, model="gemini-decision-1")
        c.tick(Climate(soil=10, soil_low=55, temp=40, temp_high=30))
        self.assertEqual(c.relays.state, {"pump": False, "fan": False})
        self.assertNotIn("ai_advice", c.snapshot())

    def test_snapshot_includes_active_advice_only_in_auto_mode_before_expiry(self):
        self.c.advise("less", "more", 100, model="gemini-decision-1", watering_confidence=0.8, ventilation_confidence=0.75)
        self.assertEqual(self.c.snapshot()["ai_advice"], {
            "watering": "less", "ventilation": "more",
            "watering_confidence": 0.8, "ventilation_confidence": 0.75, "model": "gemini-decision-1",
        })
        self.clock.t += 100
        self.assertNotIn("ai_advice", self.c.snapshot())

    def test_unknown_advice_is_refused(self):
        with self.assertRaises(ValueError):
            self.c.advise("lots", "same", 60)


class EmergencyStopTest(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.relays = SimulatedRelays()
        self.c = controller(self.clock, relays=self.relays)

    def on(self):
        return (self.relays.state["pump"], self.relays.state["fan"])

    def test_stops_both_at_once_and_refuses_to_switch_on(self):
        self.c.command("pump", True)
        self.c.command("fan", True)
        self.c.set_safety(True, False)  # no tick needed
        self.assertEqual(self.on(), (False, False))
        self.assertEqual(self.c.command("pump", True), "emergency_stop")
        self.assertEqual(self.c.command("fan", True), "emergency_stop")
        self.assertIsNone(self.c.command("fan", False))
        self.assertEqual(self.c.snapshot()["pump_reason"], "emergency_stop")
        self.c.set_mode("auto")  # changing the mode does not release it
        self.c.set_mode("manual")
        self.assertEqual(self.c.command("pump", True), "emergency_stop")
        self.c.set_safety(False, False)
        self.assertEqual(self.on(), (False, False))  # releasing starts nothing
        self.assertNotIn("pump_reason", self.c.snapshot())
        self.assertIsNone(self.c.command("pump", True))

    def test_auto_mode_waits_for_the_release(self):
        dry_and_hot = Climate(soil=10, soil_low=55, temp=40, temp_high=30, soil_high=75)
        self.c.set_mode("auto")
        self.c.set_safety(True, False)
        self.c.tick(dry_and_hot)
        self.assertEqual(self.on(), (False, False))
        self.c.set_safety(False, False)
        self.c.tick(dry_and_hot)
        self.assertEqual(self.on(), (True, True))

    def test_float_switch_stops_the_pump_only(self):
        self.c.command("pump", True)
        self.c.command("fan", True)
        self.c.set_safety(False, True)
        self.assertEqual(self.on(), (False, True))
        self.assertEqual(self.c.command("pump", True), "low_water")  # although the tank sensor reads 50 %
        self.assertEqual(self.c.snapshot()["pump_reason"], "low_water")
        self.c.set_safety(False, False)
        self.assertIsNone(self.c.command("pump", True))

    def test_float_switch_counts_even_without_a_required_level_sensor(self):
        c = controller(self.clock, level=None, require_water_level=False)
        c.set_safety(False, True)
        self.assertEqual(c.command("pump", True), "low_water")

    def test_a_relay_that_would_not_switch_off_is_tried_again(self):
        class Stuck(SimulatedRelays):
            stuck = True

            def set(self, actuator, on):
                if self.stuck and not on and self.state[actuator]:
                    raise OSError("stuck")
                super().set(actuator, on)

        relays = Stuck()
        c = controller(self.clock, relays=relays)
        c.command("pump", True)
        with self.assertLogs("control", "ERROR"):
            c.set_safety(True, False)
        self.assertTrue(relays.state["pump"])
        relays.stuck = False
        c.tick()
        self.assertFalse(relays.state["pump"])


class ClimateTest(unittest.TestCase):
    def test_pot_range_prefers_own_then_saved_type_then_builtin(self):
        types = {"Basil": {"ranges": {"soil": [10, 20]}}, "mint": {"ranges": {"soil": [30, 40]}}}
        self.assertEqual(pot_range({"plant": "Basil", "ranges": {"soil": [1, 2]}}, types, "soil"), (1, 2))
        self.assertEqual(pot_range({"plant": "Basil"}, types, "soil"), (10, 20))
        self.assertEqual(pot_range({"plant": "mint"}, types, "soil"), (30, 40))
        self.assertEqual(pot_range({"plant": "Lettuce"}, types, "soil"), (60, 80))
        self.assertEqual(pot_range({"plant": "deleted"}, types, "soil"), (55, 75))
        self.assertEqual(pot_range(None, {}, "temp"), (20, 30))

    def test_averages_fresh_online_pots_only(self):
        r = lambda soil: {"soil_moisture_pct": soil, "air_temp_c": None}
        latest = {"a": (100, r(40)), "b": (100, r(60)), "old": (-100, r(0)), "gone": (100, r(0)), "hidden": (100, r(0))}
        pots = {"b": {"plant": "Lettuce"}, "hidden": {"archived": True}}
        c = climate(latest, {"gone"}, pots, {}, now=110)
        self.assertEqual((c.soil, c.soil_low, c.soil_high), (50, 57.5, 77.5))  # (40+60)/2, (55+60)/2, (75+80)/2
        self.assertIsNone(c.temp)


class FakeSensors:
    def __init__(self):
        self.d, self.v = 24.0, 0.55

    def distance_cm(self):
        return self.d

    def tds_volts(self):
        return self.v

    def close(self):
        pass


class StationTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.clock = Clock()
        self.time = datetime(2026, 11, 25, 3, 0, tzinfo=timezone.utc)
        self.station = self.make()

    def make(self, sensors=None):
        outbox = gw.Outbox(os.path.join(self.tmp.name, "o.db"))
        g = gw.Gateway(outbox, 30)
        g.mono = self.clock
        g.now = lambda: self.time
        return Station(g, controller(self.clock, level=None), sensors or FakeSensors(), TANK, 30)

    def frames(self, type_=None):
        return [f for f in self.station.outbox.batch(1000)[1] if type_ is None or f["type"] == type_]

    def command(self, actuator="pump", state="on", age=0, ttl=15):
        return {"actuator": actuator, "state": state, "ts": self.time - timedelta(seconds=age), "ttl_s": ttl}

    def test_uploads_the_tank_at_the_upload_interval_and_state_only_on_change(self):
        for _ in range(61):
            self.station.step()
            self.clock.t += 1
        self.assertEqual(len(self.frames("tank_telemetry")), 3)  # at 0, 30 and 60 s
        self.assertEqual(self.frames("tank_telemetry")[0]["payload"]["readings"]["water_level_pct"], 50)
        self.assertEqual([f["payload"] for f in self.frames("control_state")], [{"mode": "manual", "pump": "off", "fan": "off"}])

    def test_command_is_applied_and_answered_once(self):
        self.station.step()
        self.station.command("c1", self.command())
        self.station.command("c1", self.command())  # the listener may deliver it again
        self.assertTrue(self.station.controller.relays.state["pump"])
        self.assertEqual([f["payload"] for f in self.frames("result")], [{"ref": "c1", "status": "applied"}])
        # the new state is queued just before the result, so it is there when the dashboard sees "applied"
        frames = self.frames()
        i = [f["type"] for f in frames].index("result")
        self.assertEqual((frames[i - 1]["type"], frames[i - 1]["payload"]["pump"]), ("control_state", "on"))

    def test_late_command_never_fires(self):
        self.station.step()
        self.station.command("c2", self.command(age=16))
        self.station.command("c3", self.command(age=70, ttl=9999))  # a long ttl is capped
        self.assertFalse(self.station.controller.relays.state["pump"])
        self.assertEqual({f["payload"]["error_code"] for f in self.frames("result")}, {"expired"})

    def test_malformed_command_is_ignored(self):
        self.station.command("c4", {"actuator": "heater", "state": "on", "ts": self.time, "ttl_s": 5})
        self.station.command("c5", {"actuator": "fan", "state": "on", "ts": None, "ttl_s": 5})
        self.assertEqual(self.frames("result"), [])

    def test_auto_mode_waters_dry_pots_from_their_readings(self):
        self.station.gateway.handle(f"smartflora/v1/{NODE}/telemetry", telemetry(readings={"soil_moisture_pct": 20.0}))
        self.station.set_mode("auto")
        self.station.step()
        self.assertTrue(self.station.controller.relays.state["pump"])

    def test_mode_and_plants_survive_a_restart(self):
        self.station.set_mode("auto")
        self.station.set_pots({NODE: {"plant": "Basil"}})
        again = self.make()
        self.assertEqual(again.controller.mode, "auto")
        self.assertEqual(again.pots, {NODE: {"plant": "Basil"}})

    def test_close_switches_everything_off_and_reports_it(self):
        self.station.step()
        self.station.command("c6", self.command("fan"))
        self.station.close()
        self.assertEqual(self.station.controller.relays.state, {"pump": False, "fan": False})
        self.assertEqual(self.frames("control_state")[-1]["payload"]["fan"], "off")

    def test_touchscreen_switch_follows_the_controllers_rules_and_reports_the_state(self):
        self.station.step()
        self.assertIsNone(self.station.local_command("pump", True))
        self.assertTrue(self.station.controller.relays.state["pump"])
        self.assertEqual(self.frames("control_state")[-1]["payload"]["pump"], "on")
        self.assertEqual(self.frames("result"), [])  # no command document to answer
        self.assertIsNone(self.station.local_command("pump", False))
        self.assertFalse(self.station.controller.relays.state["pump"])

    def test_touchscreen_switch_is_refused_in_auto_mode_for_low_water_and_the_emergency_stop(self):
        self.station.step()
        self.station.set_mode("auto")
        self.assertEqual(self.station.local_command("fan", True), "not_manual_mode")
        self.station.set_mode("manual")
        self.station.controller.set_safety(True, False)
        self.assertEqual(self.station.local_command("fan", True), "emergency_stop")
        self.station.controller.set_safety(False, True)
        self.assertEqual(self.station.local_command("pump", True), "low_water")
        self.assertEqual(self.station.local_command("heater", True), "bad_actuator")
        self.assertEqual(self.station.controller.relays.state, {"pump": False, "fan": False})

    def test_a_mode_chosen_on_the_touchscreen_is_kept_and_queued_for_the_cloud(self):
        self.assertTrue(self.station.set_mode_local("auto"))
        self.assertEqual(self.station.controller.mode, "auto")
        self.assertEqual([f["payload"] for f in self.frames("mode")], [{"mode": "auto"}])
        self.assertEqual(self.make().controller.mode, "auto")  # survives a restart
        self.assertFalse(self.station.set_mode_local("sleep"))
        self.assertEqual(len(self.frames("mode")), 1)


class StationSafetyTest(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.dir.cleanup)
        self.outbox = gw.Outbox(os.path.join(self.dir.name, "o.db"))
        self.g = gw.Gateway(self.outbox, interval_s=30)

    def make(self):
        clock = Clock()
        self.relays = SimulatedRelays()
        station = Station(self.g, controller(clock, relays=self.relays), FakeSensors(), TANK, 30)
        self.g.on_safety = station.apply_safety
        return station

    def states(self):
        return [f["payload"] for f in self.outbox.batch()[1] if f["type"] == "control_state"]

    def test_a_message_switches_off_and_reports_before_the_next_step(self):
        station = self.make()
        station.controller.command("pump", True)
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        self.assertFalse(self.relays.state["pump"])
        self.assertEqual(self.states()[-1], {"mode": "manual", "pump": "off", "fan": "off", "pump_reason": "emergency_stop"})
        self.g.handle(SAFETY_TOPIC, switches())
        self.assertEqual(self.states()[-1], {"mode": "manual", "pump": "off", "fan": "off"})

    def test_a_stop_holds_from_the_start_after_a_restart(self):
        self.g.handle(SAFETY_TOPIC, switches(estop=True))
        self.g = gw.Gateway(self.outbox, interval_s=30)
        self.assertEqual(self.make().controller.command("pump", True), "emergency_stop")


class StationSinkTest(unittest.TestCase):
    def test_station_frames_are_stored_on_the_gateway(self):
        db = FakeDb()
        sink = gw.FirestoreSink("gw-e45f011b7cc8", db=db)
        ts = "2026-11-25T03:00:00.000Z"
        sink.write([
            {"id": "t1", "type": "tank_telemetry", "ts": ts, "payload": {"readings": {"water_level_pct": 50}, "faults": []}},
            {"id": "s1", "type": "control_state", "ts": ts, "payload": {"mode": "auto", "pump": "off", "fan": "on"}},
            {"id": "r1", "type": "result", "ts": ts, "payload": {"ref": "cmd-1", "status": "rejected", "error_code": "expired"}},
        ])
        paths = {(path, tuple(merge) if isinstance(merge, list) else merge): data for path, data, merge in db.sets}
        base = "/gateways/gw-e45f011b7cc8"
        self.assertEqual(paths[(base + "/tank_readings/t1", None)]["readings"], {"water_level_pct": 50})
        self.assertEqual(paths[(base, ("tank",))]["tank"]["readings"], {"water_level_pct": 50})
        self.assertEqual(paths[(base, ("control",))]["control"]["fan"], "on")
        result = paths[(base + "/commands/cmd-1", ("result",))]["result"]
        self.assertEqual((result["status"], result["error_code"]), ("rejected", "expired"))
        self.assertNotIn("ref", result)


class FlushTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(self.tmp.cleanup)
        self.outbox = gw.Outbox(os.path.join(self.tmp.name, "o.db"))
        self.outbox.add({"id": "x"})

    def test_uploads_what_is_queued(self):
        sink = FakeSink([None])
        gw.flush(self.outbox, sink)
        self.assertEqual((sink.written, self.outbox.batch()[1]), ([[{"id": "x"}]], []))

    def test_a_failure_keeps_the_frames(self):
        gw.flush(self.outbox, FakeSink([OSError("offline")]))
        self.assertEqual(self.outbox.batch()[1], [{"id": "x"}])


if __name__ == "__main__":
    unittest.main()
