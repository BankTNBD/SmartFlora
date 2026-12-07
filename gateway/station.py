"""The greenhouse station: samples the tank, runs the controller and talks to the dashboard through the gateway.

Up: `tank_telemetry`, `control_state` and `result` frames go into the same outbox as the node telemetry.
Down: the mode, the pots' plants and ranges, and switch commands are pushed in by cloud.py. The mode and plant settings
are kept in the outbox database, so auto mode carries on with them after a restart without internet.
"""
import logging
import threading
from datetime import timedelta

from control import ACTUATORS, MODES, climate
from hardware import read_tank

log = logging.getLogger("station")

MAX_TTL_S = 60


class Station:
    def __init__(self, gateway, controller, sensors, tank_cfg, upload_interval_s):
        self.gateway = gateway  # for the nodes' readings, frames and the outbox
        self.outbox = gateway.outbox
        self.controller = controller
        self.sensors = sensors
        self.tank_cfg = tank_cfg
        self.sample_interval = tank_cfg.get("sample_interval_s", 5)
        self.upload_interval = upload_interval_s
        self.sampled = self.uploaded = float("-inf")
        self.reported = None  # the last control_state queued
        self.tank = None  # (monotonic time, readings) of the last tank sample, for the alerts
        self.pots = self.outbox.load("pots") or {}
        self.types = self.outbox.load("types") or {}
        self.handled = set()  # ids of commands already answered
        self.lock = threading.RLock()
        mode = self.outbox.load("mode")
        if mode:
            controller.set_mode(mode)
        controller.set_safety(*gateway.node_safety())  # a stop from before the restart

    def apply_safety(self):
        """The nodes' emergency stop and float switch to the controller, then up to the dashboard."""
        # Read inside the controller's lock, so that of two threads the later one cannot apply the older state. Not
        # inside this station's lock: the relays must not wait for a tank sample.
        with self.controller.lock:
            self.controller.set_safety(*self.gateway.node_safety())
        self.report()

    def set_mode(self, mode):
        with self.lock:
            self.controller.set_mode(mode)
            self.outbox.save("mode", self.controller.mode)
            self.report()

    def set_mode_local(self, mode):
        """The mode chosen on the touchscreen. Also queued for Firestore, so that the dashboard follows and the cloud's
        copy does not put the old mode back. False for a mode that does not exist."""
        if mode not in MODES:
            return False
        with self.lock:
            self.set_mode(mode)
            self.outbox.add(self.gateway._frame("mode", self.gateway.now(), {"mode": mode}))
        return True

    def local_command(self, actuator, on):
        """A switch from the touchscreen: the controller's own rules apply, as for the dashboard. Returns None when
        applied, else the error code (`not_manual_mode`, `low_water`, `emergency_stop`, ...). Nothing goes to the cloud
        beyond the new control state, since there is no command document to answer."""
        if actuator not in ACTUATORS:
            return "bad_actuator"
        with self.lock:
            error = self.controller.command(actuator, bool(on))
            if error:
                log.info("touchscreen switch %s %s rejected: %s", actuator, "on" if on else "off", error)
            self.report()
            return error

    def set_pots(self, pots):
        with self.lock:
            self.pots = pots
            self.outbox.save("pots", pots)

    def set_types(self, types):
        with self.lock:
            self.types = types
            self.outbox.save("types", types)

    def command(self, command_id, data):
        """A command document from the dashboard: {actuator, state, ts (server time), ttl_s}. Answered with a `result`."""
        with self.lock:
            if command_id in self.handled:
                return
            self.handled.add(command_id)
            actuator, state, ts, ttl = (data.get(k) for k in ("actuator", "state", "ts", "ttl_s"))
            if actuator not in ACTUATORS or state not in ("on", "off") or ts is None or not isinstance(ttl, (int, float)):
                log.warning("ignored malformed command %s", command_id)
                return
            # A command is a live action: one that arrives late (after a reconnect, say) must not fire.
            expired = self.gateway.now() > ts + timedelta(seconds=min(ttl, MAX_TTL_S))
            error = self.controller.command(actuator, state == "on", expired)
            payload = {"ref": command_id, "status": "rejected" if error else "applied"}
            if error:
                payload["error_code"] = error
                log.info("command %s (%s %s) rejected: %s", command_id, actuator, state, error)
            self.report()  # before the result, so the new state is there when the dashboard sees "applied"
            self.outbox.add(self.gateway._frame("result", self.gateway.now(), payload))

    def report(self):
        """Queue the control state if it changed since it was last queued."""
        with self.lock:
            state = self.controller.snapshot()
            if state != self.reported:
                self.reported = state
                self.outbox.add(self.gateway._frame("control_state", self.gateway.now(), state))

    def step(self):
        """One turn of the loop, about once a second: sample when due, control, report."""
        with self.lock:
            now = self.gateway.mono()
            if now - self.sampled >= self.sample_interval:
                self.sampled = now
                ts = self.gateway.now()
                readings, faults = read_tank(self.sensors, self.tank_cfg)
                self.controller.set_level(readings["water_level_pct"])
                self.tank = (now, readings)
                if now - self.uploaded >= self.upload_interval:
                    self.uploaded = now
                    self.outbox.add(self.gateway._frame("tank_telemetry", ts, {"readings": readings, "faults": faults}))
            with self.controller.lock:
                self.controller.set_safety(*self.gateway.node_safety())
            latest, offline = self.gateway.node_readings()
            self.controller.tick(climate(latest, offline, self.pots, self.types, now))
            self.report()

    def snapshot(self):
        """What the alerts look at, taken consistently from another thread."""
        with self.lock:
            return {"tank": self.tank, "control": self.controller.snapshot(), "pots": self.pots, "types": self.types}

    def run(self, stop):
        while not stop.wait(1):
            try:
                self.step()
            except Exception:
                # Never leave something running because the loop broke.
                log.exception("control loop failed; switching everything off")
                self.controller.close()

    def close(self):
        """Pump and fan off, and queue that state: the dashboard must not keep showing them as running."""
        with self.lock:
            self.controller.close()
            self.report()
        self.sensors.close()
        self.controller.relays.close()
