"""Pump and fan control: what the relays should be, and why. No hardware and no network here.

Two modes (contracts/common/common.schema.json `mode`):
  manual  the user switches the actuators from the dashboard
  auto    this controller does (docs/design/DESIGN.md §4.2): the pump when the average soil moisture of the pots is
          below the average lower bound + 5, the fan when the average air temperature is above the upper bound - 1 or
          the average humidity above the upper bound - 3. In auto mode the AI (ai.py) may advise watering or ventilating
          less or more than that, which moves those switching points for a limited time (switch_points)

Safety rules, in both modes: while a node reports the emergency stop, pump and fan are off and stay off; the pump never
runs while the tank is below the minimum level (or its level is unknown, or a node's float switch reports low water),
and never longer than pump_max_on_s at a time. AI advice changes none of them, and it never switches a relay itself.
"""
import logging
import threading
import time
from dataclasses import dataclass

log = logging.getLogger("control")

ACTUATORS = ("pump", "fan")
MODES = ("auto", "manual")
NODE_STALE_S = 120  # pot readings older than this are ignored (the dashboard's STALE_MS)
LEVEL_STALE_S = 30  # a tank level older than this is unknown
ADVICE = ("less", "same", "more")
NO_ADVICE = {"pump": "same", "fan": "same"}
# How far inside the optimal range auto mode switches, by the AI's advice ("same": without advice). The pump runs when
# soil < lower bound + margin, the fan when temperature or humidity > upper bound - margin.
SOIL_MARGINS = {"less": 0, "same": 5, "more": 10}
TEMP_MARGINS = {"less": 0, "same": 1, "more": 3}
HUM_MARGINS = {"less": 0, "same": 3, "more": 8}
TEMP_HYSTERESIS, HUM_HYSTERESIS = 0.5, 2  # a running fan stops this far below the point that started it
FAN_MIN_SWITCH_S = 30  # in auto mode the fan relay changes at most this often

# Default optimal ranges, the same as BUILTIN in dashboard/web/lib/plants.ts (DESIGN.md §4.1).
BUILTIN_RANGES = {
    "Tomato": {"soil": (55, 75), "temp": (20, 30), "hum": (55, 75)},
    "Basil": {"soil": (50, 70), "temp": (18, 28), "hum": (40, 65)},
    "Lettuce": {"soil": (60, 80), "temp": (15, 22), "hum": (50, 70)},
    "Chili pepper": {"soil": (45, 65), "temp": (22, 32), "hum": (50, 70)},
}
DEFAULT_PLANT = "Tomato"
FIELDS = {"soil": "soil_moisture_pct", "temp": "air_temp_c", "hum": "air_humidity_pct"}


@dataclass
class Climate:
    """Averages over the pots with fresh readings; None where no pot has a value. The bounds are the averages of those
    same pots' optimal ranges: the soil's lower and upper bound, the temperature's and humidity's upper bounds."""

    soil: float | None = None
    soil_low: float | None = None
    temp: float | None = None
    temp_high: float | None = None
    hum: float | None = None
    hum_high: float | None = None
    soil_high: float | None = None


def _pair(v):
    if isinstance(v, (list, tuple)) and len(v) == 2 and all(isinstance(x, (int, float)) and not isinstance(x, bool) for x in v):
        return (v[0], v[1])
    return None


def pot_range(config, types, metric):
    """A pot's optimal range: its own override, else its plant type's (saved or built-in), else Tomato's."""
    config = config or {}
    own = _pair((config.get("ranges") or {}).get(metric))
    if own:
        return own
    plant = config.get("plant") or DEFAULT_PLANT
    saved = _pair(((types.get(plant) or {}).get("ranges") or {}).get(metric))
    return saved or BUILTIN_RANGES.get(plant, BUILTIN_RANGES[DEFAULT_PLANT])[metric]


def climate(latest, offline, pots, types, now):
    """latest: {node_id: (monotonic time, readings)}; offline: node ids that said they went away; pots: {node_id:
    config} from the cloud (archived pots are ignored); types: {plant id: plant type document}."""
    result = Climate()
    for metric, wanted in (("soil", (("soil_low", 0), ("soil_high", 1))), ("temp", (("temp_high", 1),)),
                           ("hum", (("hum_high", 1),))):
        values, ranges = [], []
        for node_id, (at, readings) in latest.items():
            config = pots.get(node_id) or {}
            v = readings.get(FIELDS[metric])
            if v is None or node_id in offline or config.get("archived") or now - at > NODE_STALE_S:
                continue
            values.append(v)
            ranges.append(pot_range(config, types, metric))
        if values:
            setattr(result, metric, sum(values) / len(values))
            for bound, index in wanted:
                setattr(result, bound, sum(r[index] for r in ranges) / len(ranges))
    return result


def switch_points(c, advice=NO_ADVICE):
    """Where auto mode switches for this climate: {"soil_below", "temp_above", "hum_above"}, None without data. advice:
    {"pump": ..., "fan": ...} from ADVICE. Advice to water more never aims above the middle of the soil's range."""
    soil = SOIL_MARGINS[advice["pump"]]
    if advice["pump"] == "more" and c.soil_low is not None and c.soil_high is not None:
        soil = max(SOIL_MARGINS["same"], min(soil, (c.soil_high - c.soil_low) / 2))
    return {"soil_below": None if c.soil_low is None else c.soil_low + soil,
            "temp_above": None if c.temp_high is None else c.temp_high - TEMP_MARGINS[advice["fan"]],
            "hum_above": None if c.hum_high is None else c.hum_high - HUM_MARGINS[advice["fan"]]}


class Controller:
    """Owns the relays. Thread safe: the sensor loop ticks it while cloud commands arrive on other threads."""

    def __init__(self, relays, cfg=None, mono=time.monotonic):
        cfg = cfg or {}
        self.relays = relays
        self.mono = mono
        mode = cfg.get("default_mode", "manual")
        self.mode = mode if mode in MODES else "manual"
        self.min_level = cfg.get("min_water_level_pct", 10)
        self.require_level = cfg.get("require_water_level", True)
        self.pump_max_on = cfg.get("pump_max_on_s", 60)
        self.pump_pulse = min(cfg.get("pump_pulse_s", 10), self.pump_max_on)
        self.pump_rest = cfg.get("pump_rest_s", 120)
        self.on = {a: False for a in ACTUATORS}
        self.pump_reason = None  # why the pump was last forced off or refused: "low_water" | "max_runtime"
        self.level, self.level_at = None, 0.0
        self.estop = self.float_low = False  # from the nodes' switches (set_safety)
        self.pump_since = 0.0
        self.rest_until = float("-inf")
        self.fan_changed = float("-inf")
        self.advised, self.advised_until = NO_ADVICE, float("-inf")
        self.advice_meta = None
        self.lock = threading.RLock()
        for a in ACTUATORS:  # known state from the start
            self.relays.set(a, False)

    def set_level(self, pct):
        with self.lock:
            self.level, self.level_at = pct, self.mono()

    def advise(self, watering, ventilation, valid_s, *, model=None, watering_confidence=None, ventilation_confidence=None, at=None):
        """The AI's advice for auto mode, forgotten after valid_s so that a silent AI leaves the normal rules."""
        if watering not in ADVICE or ventilation not in ADVICE:
            raise ValueError(f"advice must be one of {ADVICE}: {watering!r}, {ventilation!r}")
        meta = {}
        if model is not None:
            meta["model"] = model
        if watering_confidence is not None:
            meta["watering_confidence"] = watering_confidence
        if ventilation_confidence is not None:
            meta["ventilation_confidence"] = ventilation_confidence
        if at is not None:
            meta["at"] = at
        with self.lock:
            self.advised = {"pump": watering, "fan": ventilation}
            self.advised_until = self.mono() + valid_s
            self.advice_meta = meta

    def advice(self):
        """The advice in force now: {"pump": ..., "fan": ...}."""
        with self.lock:
            return dict(self.advised if self.mono() < self.advised_until else NO_ADVICE)

    def set_safety(self, estop, water_low):
        """The emergency stop and float switch as the nodes report them. Acts at once, without waiting for tick()."""
        with self.lock:
            self.estop, self.float_low = estop, water_low
            if estop:
                for a in ACTUATORS:
                    self._switch(a, False)
            elif water_low and self.on["pump"] and self._switch("pump", False):
                self.pump_reason = "low_water"

    def water_ok(self):
        if self.float_low:
            return False
        if not self.require_level:
            return True
        return self.level is not None and self.mono() - self.level_at <= LEVEL_STALE_S and self.level >= self.min_level

    def snapshot(self):
        with self.lock:
            state = {"mode": self.mode, **{a: "on" if self.on[a] else "off" for a in ACTUATORS}}
            reason = "emergency_stop" if self.estop else "low_water" if self.float_low else self.pump_reason
            if reason:
                state["pump_reason"] = reason
            if self.mode == "auto" and self.mono() < self.advised_until:
                state["ai_advice"] = {
                    "watering": self.advised["pump"],
                    "ventilation": self.advised["fan"],
                    **(self.advice_meta or {}),
                }
            return state

    def _switch(self, actuator, on):
        """True when the relay is now in the wanted position."""
        if self.on[actuator] == on:
            return True
        try:
            self.relays.set(actuator, on)
        except Exception:
            log.exception("could not switch the %s %s", actuator, "on" if on else "off")
            return False
        self.on[actuator] = on
        if actuator == "pump" and on:
            self.pump_since = self.mono()
            self.pump_reason = None
        if actuator == "fan":
            self.fan_changed = self.mono()
        log.info("%s %s", actuator, "on" if on else "off")
        return True

    def set_mode(self, mode):
        """Changing mode starts from everything off, so nothing is left running by the mode that was left."""
        with self.lock:
            if mode not in MODES or mode == self.mode:
                return
            for a in ACTUATORS:
                self._switch(a, False)
            self.mode = mode
            self.pump_reason = None
            self.rest_until = self.fan_changed = float("-inf")
            log.info("mode: %s", mode)

    def command(self, actuator, on, expired=False):
        """A switch request from the user. Returns None when applied, else an error_code of the uplink `result`."""
        with self.lock:
            if expired:
                return "expired"
            if self.mode != "manual":
                return "not_manual_mode"
            if on and self.estop:
                return "emergency_stop"
            if actuator == "pump" and on and not self.water_ok():
                self.pump_reason = "low_water"
                return "low_water"
            return None if self._switch(actuator, on) else "actuator_fault"

    def tick(self, now_climate=None):
        """Apply the safety rules and, in auto mode, the control rules. Call about once a second."""
        with self.lock:
            now = self.mono()
            if self.estop:
                for a in ACTUATORS:  # again, should a relay have failed to switch off
                    self._switch(a, False)
                return
            if self.on["pump"]:
                if not self.water_ok():
                    if self._switch("pump", False):
                        self.pump_reason = "low_water"
                elif now - self.pump_since >= self.pump_max_on:
                    if self._switch("pump", False):
                        self.pump_reason = "max_runtime"
                        self.rest_until = now + self.pump_rest
            if self.mode == "auto":
                c = now_climate or Climate()
                self._auto_pump(c, now)
                self._auto_fan(c, now)

    def _auto_pump(self, c, now):
        # Water in short pulses and then wait: the soil sensors take a while to notice, so running until they do would
        # flood the pots.
        if self.on["pump"]:
            if now - self.pump_since >= self.pump_pulse and self._switch("pump", False):
                self.rest_until = now + self.pump_rest
        elif c.soil is not None and c.soil < switch_points(c, self.advice())["soil_below"] and now >= self.rest_until:
            if self.water_ok():
                self._switch("pump", True)
            else:
                self.pump_reason = "low_water"

    def _auto_fan(self, c, now):
        running = self.on["fan"]
        at = switch_points(c, self.advice())
        hot = c.temp is not None and c.temp > at["temp_above"] - (TEMP_HYSTERESIS if running else 0)
        humid = c.hum is not None and c.hum > at["hum_above"] - (HUM_HYSTERESIS if running else 0)
        want = hot or humid
        # with no data at all the fan stops at once; otherwise the relay is not toggled more often than needed
        if want != running and (now - self.fan_changed >= FAN_MIN_SWITCH_S or (c.temp is None and c.hum is None)):
            self._switch("fan", want)

    def close(self):
        """Everything off, e.g. when the service stops."""
        with self.lock:
            for a in ACTUATORS:
                self._switch(a, False)
