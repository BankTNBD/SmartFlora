"""The sensors and relays wired to the Pi, and a simulated set for running without them.

Wiring (BCM pin numbers, all set in gateway.toml):
  Ultrasonic HC-SR04 / JSN-SR04T   trigger -> GPIO 23, echo -> GPIO 24 through a voltage divider (echo is 5 V,
                                   the Pi's pins take 3.3 V: e.g. 1 kOhm from echo to the pin, 2 kOhm from pin to GND)
  TDS probe board                  analog out -> ADS1115 A0; ADS1115 on I2C (SDA GPIO 2, SCL GPIO 3), powered 3.3 V
  Relay module                     IN1 (water pump) -> GPIO 17, IN2 (fan) -> GPIO 27
The GPIO libraries are imported only when the real hardware is used, so everything else runs on any computer.
"""
import random
import statistics
import time

BLIND_CM = 2.0  # closer than this an ultrasonic sensor cannot measure
MAX_RANGE_M = 4.0
ECHO_TIMEOUT_S = 2.0  # without an echo for this long the ultrasonic sensor counts as not answering
ADS_FULL_SCALE_V = 4.096


class SensorError(Exception):
    def __init__(self, code):
        super().__init__(code)
        self.code = code  # a tankFault code from contracts/common/common.schema.json


def level_from_distance(distance_cm, empty_cm, full_cm):
    """Water level 0-100 % from the sensor-to-water distance: empty_cm is the distance to the bottom of the empty tank,
    full_cm the distance to the water of a full one."""
    if empty_cm <= full_cm:
        raise ValueError("empty_distance_cm must be larger than full_distance_cm")
    return round(min(100.0, max(0.0, (empty_cm - distance_cm) / (empty_cm - full_cm) * 100)), 1)


def tds_from_voltage(volts, water_temp_c=25.0, factor=1.0):
    """TDS in ppm from the probe board's output voltage (the usual Gravity-style board), compensated to 25 °C.
    `factor` calibrates against a known solution."""
    v = volts / (1.0 + 0.02 * (water_temp_c - 25.0))
    return round(max(0.0, (133.42 * v**3 - 255.86 * v**2 + 857.39 * v) * 0.5 * factor))


def read_tank(sensors, cfg):
    """One sample as (readings, faults) in the contract's shape: a sensor that fails reads None and is listed."""
    readings, faults = {}, []
    try:
        d = sensors.distance_cm()
        if d < BLIND_CM or d > cfg["empty_distance_cm"] * 1.5:
            raise SensorError("out_of_range")
        readings["water_distance_cm"] = round(d, 1)
        readings["water_level_pct"] = level_from_distance(d, cfg["empty_distance_cm"], cfg["full_distance_cm"])
    except SensorError as e:
        readings["water_distance_cm"] = readings["water_level_pct"] = None
        faults.append({"sensor": "ultrasonic", "code": e.code})
    try:
        ppm = tds_from_voltage(sensors.tds_volts(), cfg.get("water_temp_c", 25.0), cfg.get("tds_factor", 1.0))
        if ppm > 5000:
            raise SensorError("out_of_range")
        readings["water_tds_ppm"] = ppm
    except SensorError as e:
        readings["water_tds_ppm"] = None
        faults.append({"sensor": "tds", "code": e.code})
    return readings, faults


class PiSensors:
    def __init__(self, cfg):
        from gpiozero import DistanceSensor
        from smbus2 import SMBus

        # On its own gpiozero keeps returning the median of the old echoes after the sensor goes silent, and blocks for
        # good if there never was one. So note when the last echo came in, and don't wait for a full queue (partial).
        class TimedDistanceSensor(DistanceSensor):
            last_echo = None

            def _read(self):
                value = super()._read()
                if value is not None:
                    self.last_echo = time.monotonic()
                return value

        self.ultrasonic = TimedDistanceSensor(
            echo=cfg.get("echo_pin", 24),
            trigger=cfg.get("trig_pin", 23),
            max_distance=MAX_RANGE_M,
            queue_len=5,
            partial=True,
        )
        deadline = time.monotonic() + ECHO_TIMEOUT_S
        while not self.ultrasonic.value and time.monotonic() < deadline:  # so the first sample already has a value
            time.sleep(0.05)
        self.bus = SMBus(cfg.get("i2c_bus", 1))
        self.address = cfg.get("ads_address", 0x48)
        self.channel = cfg.get("tds_channel", 0)

    def distance_cm(self):
        last = self.ultrasonic.last_echo
        if last is None or time.monotonic() - last > ECHO_TIMEOUT_S:
            raise SensorError("no_response")
        d = self.ultrasonic.distance  # metres
        if d >= MAX_RANGE_M * 0.99:
            raise SensorError("no_response")
        return d * 100

    def _ads_volts(self):
        # ADS1115 config register: start one conversion, AINx against GND, ±4.096 V, single shot, 128 samples/s
        config = 0x8000 | ((4 + self.channel) << 12) | (0b001 << 9) | (1 << 8) | (0b100 << 5) | 0b11
        self.bus.write_i2c_block_data(self.address, 0x01, [config >> 8, config & 0xFF])
        time.sleep(0.01)
        hi, lo = self.bus.read_i2c_block_data(self.address, 0x00, 2)
        raw = (hi << 8) | lo
        if raw > 0x7FFF:
            raw -= 0x10000
        return raw * ADS_FULL_SCALE_V / 32768

    def tds_volts(self):
        try:
            return max(0.0, statistics.median(self._ads_volts() for _ in range(5)))
        except OSError as e:  # the chip does not answer on I2C
            raise SensorError("disconnected") from e

    def close(self):
        self.ultrasonic.close()
        self.bus.close()


class PiRelays:
    def __init__(self, cfg):
        from gpiozero import OutputDevice

        # Most relay boards switch on when the input is pulled LOW (active_low).
        active_high = not cfg.get("active_low", True)
        self.devices = {
            "pump": OutputDevice(cfg.get("pump_pin", 17), active_high=active_high, initial_value=False),
            "fan": OutputDevice(cfg.get("fan_pin", 27), active_high=active_high, initial_value=False),
        }

    def set(self, actuator, on):
        self.devices[actuator].on() if on else self.devices[actuator].off()

    def close(self):
        for d in self.devices.values():
            d.off()
            d.close()


class SimulatedRelays:
    def __init__(self):
        self.state = {"pump": False, "fan": False}

    def set(self, actuator, on):
        self.state[actuator] = on

    def close(self):
        pass


class SimulatedSensors:
    """A tank that empties while the pump runs and is slowly topped up otherwise, with slightly noisy readings."""

    def __init__(self, cfg, relays, mono=time.monotonic):
        self.empty, self.full = cfg["empty_distance_cm"], cfg["full_distance_cm"]
        self.relays, self.mono = relays, mono
        self.level, self.at = 70.0, mono()

    def distance_cm(self):
        now = self.mono()
        rate = -0.5 if self.relays.state["pump"] else 0.02  # percent per second
        self.level = min(100.0, max(0.0, self.level + rate * (now - self.at)))
        self.at = now
        return self.empty - (self.empty - self.full) * self.level / 100 + random.uniform(-0.1, 0.1)

    def tds_volts(self):
        return 0.55 + random.uniform(-0.01, 0.01)  # roughly 200 ppm

    def close(self):
        pass


def build(cfg):
    """(sensors, relays) for the [hardware] driver in the config: "pi" or "simulate"."""
    driver = cfg["hardware"].get("driver", "pi")
    if driver == "simulate":
        relays = SimulatedRelays()
        return SimulatedSensors(cfg["tank"], relays), relays
    if driver == "pi":
        relays = PiRelays(cfg.get("relays", {}))  # first, so the relays are off before anything else can fail
        return PiSensors(cfg["tank"]), relays
    raise ValueError(f'unknown hardware driver "{driver}" (use "pi" or "simulate")')
