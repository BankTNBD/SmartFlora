"""AI advice for auto mode: a Gemini decision model looks at the last hour of the greenhouse and says whether to water,
and to ventilate, less than, the same as or more than the normal rules would.

control.py moves its switching points by that advice for two intervals; the model never switches a relay and the safety
rules do not depend on it. Without internet, or after failed calls, the advice runs out and auto mode carries on with
its normal rules. Every question and answer is appended to a JSON Lines file, and a change of the advice in force is
reported like an alert (dashboard history and Discord).

Needs [ai] in the config, a station ([hardware]) and the API key in the GEMINI_API_KEY environment variable (README).
Only sensor values, plant types and their ranges are sent: no pot or greenhouse names.

Check the key and the model with made-up readings:  GEMINI_API_KEY=... python ai.py
"""
import json
import logging
import os
import sys
import time
from collections import deque
from datetime import datetime, timezone
from pathlib import Path

from control import ADVICE, FIELDS, NO_ADVICE, NODE_STALE_S, climate, pot_range, switch_points

log = logging.getLogger("ai")

DEFAULTS = {"model": "gemini-decision-1", "interval_s": 1800, "min_confidence": 0.6, "timeout_s": 30}
MIN_INTERVAL_S = 60
LOOP_S = 1  # how often the actuators are looked at, to count how long they ran
SAMPLE_S = 30  # how often the readings are kept
HISTORY_S = 3600
SERIES_STEP_S = 300  # spacing of the past values sent to the model
WARMUP_S = 120  # the first question waits for this much history
RETRY_S = 300  # after a failed call, unless the interval is shorter
READINGS = ("soil_moisture_pct", "soil_temp_c", "air_temp_c", "air_humidity_pct", "light_lux")
ALERT_KEY = "ai_told"  # in the outbox settings: the advice last reported

CONTEXT = ("A small greenhouse with potted plants. One water pump waters all pots and one fan ventilates the greenhouse. "
           "A controller already waters when soil gets close to the lower end of the optimal range and ventilates when "
           "temperature or humidity gets close to the upper end. Readings of the last hour, oldest first, as "
           "[minutes ago, value], as JSON:\n")
QUESTIONS = {
    "watering": {
        "type": "choice",
        "instructions": "Compared with the normal schedule, should the pots now get less water, the same, or more?",
        "criteria": {
            "less": "Soil is wet enough: well inside or above its optimal range and steady or rising, or cool and humid "
                    "conditions mean it will stay moist. Watering at the normal point risks overwatering.",
            "same": "Nothing calls for a change: soil behaves normally for these plants, or the data does not show enough.",
            "more": "Soil is dry or drying fast for these plants, or heat, strong light and dry air will dry it soon. "
                    "Water earlier than normal.",
        },
    },
    "ventilation": {
        "type": "choice",
        "instructions": "Compared with the normal schedule, should the greenhouse now be ventilated less, the same, or more?",
        "criteria": {
            "less": "Air is cool or dry for these plants and steady or falling: ventilating at the normal point would "
                    "dry or cool them for no gain.",
            "same": "Nothing calls for a change, or the data does not show enough.",
            "more": "Temperature or humidity is high or rising fast for these plants: ventilate earlier than normal.",
        },
    },
}


def gemini(model, api_key, timeout_s):
    """ask(state) -> {question: {"choice", "confidence", "probabilities"}} through the Gemini Decisions API."""
    from google import genai

    client = genai.Client(api_key=api_key, http_options={"api_version": "v1beta"})

    def ask(state):
        result = client.decisions.create(model=model, input=CONTEXT + json.dumps(state), questions=QUESTIONS,
                                         timeout=timeout_s)
        answers = {}
        for name in QUESTIONS:
            a = (result.answers or {}).get(name)
            if a is None or getattr(a, "choice", None) not in ADVICE:
                raise ValueError(f"no usable answer to {name!r}: {a!r} {result.prompt_feedback or ''}")
            answers[name] = {"choice": a.choice, "confidence": a.confidence, "probabilities": dict(a.probabilities)}
        return answers

    return ask


def fresh_pots(latest, offline, pots, now):
    """{node_id: readings} of the pots the controller would count (control.climate)."""
    return {n: readings for n, (at, readings) in latest.items()
            if n not in offline and not (pots.get(n) or {}).get("archived") and now - at <= NODE_STALE_S}


def series(samples, now, value):
    """[[minutes ago, value], ...] from the kept samples, about SERIES_STEP_S apart, oldest and newest included."""
    out, last = [], None
    for i, s in enumerate(samples):
        v = value(s)
        if v is None:
            continue
        if last is None or s["at"] - last >= SERIES_STEP_S - LOOP_S or i == len(samples) - 1:
            out.append([round((now - s["at"]) / 60), round(v, 1)])
            last = s["at"]
    return out


def describe_state(samples, pots, types, now, previous):
    """What the model is told. samples: the kept history, oldest first; previous: the advice in force."""
    samples = list(samples)
    result = []
    for node_id in sorted(samples[-1]["pots"]):
        config = pots.get(node_id) or {}
        readings = {}
        for field in READINGS:
            points = series(samples, now, lambda s, f=field: (s["pots"].get(node_id) or {}).get(f))
            if points:
                readings[field] = points
        result.append({
            "pot": len(result) + 1,
            "plant": config.get("plant") or "Tomato",
            "optimal_ranges": {FIELDS[m]: list(pot_range(config, types, m)) for m in FIELDS},
            "readings": readings,
        })
    span = max(1.0, sum(s["seconds"] for s in samples))
    return {
        "local_time": datetime.now().strftime("%H:%M"),
        "pots": result,
        "tank_water_level_pct": series(samples, now, lambda s: s["tank"]),
        "minutes_covered": round((now - samples[0]["at"]) / 60),
        "pump_ran_seconds": round(sum(s["pump_s"] for s in samples)),
        "fan_ran_share": round(sum(s["fan_s"] for s in samples) / span, 2),
        "advice_in_force": {"watering": previous["pump"], "ventilation": previous["fan"]},
    }


class Advisor:
    """Keeps the history, asks the model every interval while in auto mode, and hands its advice to the controller."""

    def __init__(self, gateway, station, ask, cfg=None, report=None, log_path=None):
        cfg = {**DEFAULTS, **(cfg or {})}
        self.gateway = gateway
        self.station = station
        self.ask = ask
        self.model = cfg["model"]
        self.interval = max(MIN_INTERVAL_S, cfg["interval_s"])
        self.min_confidence = cfg["min_confidence"]
        self.report = report or (lambda event: None)
        self.log_path = log_path
        self.samples = deque()
        self.running = {"pump": 0.0, "fan": 0.0, "seconds": 0.0}  # since the last sample
        self.looked = None  # monotonic time of the last step
        self.started = gateway.mono()
        self.next_ask = float("-inf")
        self.last = None  # (applied advice, confidences) of the last answer

    def step(self):
        now = self.gateway.mono()
        s = self.station.snapshot()
        latest, offline = self.gateway.node_readings()
        self._keep(s, fresh_pots(latest, offline, s["pots"], now), now)
        if s["control"]["mode"] != "auto":
            return
        if now >= self.next_ask and now - self.started >= WARMUP_S and self.samples and self.samples[-1]["pots"]:
            self._consult(s, latest, offline, now)
        self._tell()

    def _keep(self, s, pots, now):
        """Count how long the actuators run, and keep a sample of the readings every SAMPLE_S."""
        passed = 0.0 if self.looked is None else now - self.looked
        self.looked = now
        self.running["seconds"] += passed
        for a in ("pump", "fan"):
            if s["control"][a] == "on":
                self.running[a] += passed
        if self.samples and now - self.samples[-1]["at"] < SAMPLE_S:
            return
        tank = s["tank"][1].get("water_level_pct") if s["tank"] else None
        self.samples.append({"at": now, "pots": pots, "tank": tank, "pump_s": self.running["pump"],
                             "fan_s": self.running["fan"], "seconds": self.running["seconds"]})
        self.running = {"pump": 0.0, "fan": 0.0, "seconds": 0.0}
        while self.samples and now - self.samples[0]["at"] > HISTORY_S:
            self.samples.popleft()

    def _consult(self, s, latest, offline, now):
        controller = self.station.controller
        before = controller.advice()
        state = describe_state(self.samples, s["pots"], s["types"], now, before)
        record = {"ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "model": self.model, "state": state}
        began = time.monotonic()
        try:
            answers = self.ask(state)
        except Exception as e:
            self.next_ask = now + min(self.interval, RETRY_S)
            log.warning("no advice from %s: %s", self.model, e)
            self._record({**record, "latency_ms": round(1000 * (time.monotonic() - began)), "error": str(e)[:500]})
            return
        latency = round(1000 * (time.monotonic() - began))
        # An unsure answer counts as "same": the normal rules.
        wanted = {name: a["choice"] if a["confidence"] >= self.min_confidence else "same" for name, a in answers.items()}
        applied = {"pump": wanted["watering"], "fan": wanted["ventilation"]}
        c = climate(latest, offline, s["pots"], s["types"], now)
        at = self.gateway.now().astimezone(timezone.utc).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        conf = {name + "_confidence": round(a["confidence"], 2) for name, a in answers.items()}
        controller.advise(applied["pump"], applied["fan"], 2 * self.interval, model=self.model, at=at, **conf)
        self.next_ask = now + self.interval
        self.last = (applied, conf)
        log.info("advice: watering %s, ventilation %s (%d ms) %s", applied["pump"], applied["fan"], latency,
                 {n: f"{a['choice']} {a['confidence']:.2f}" for n, a in answers.items()})
        self._record({**record, "latency_ms": latency, "answers": answers, "applied": applied,
                      "switch_points": {"before": switch_points(c, before), "after": switch_points(c, applied)}})

    def _tell(self):
        """Report the advice in force when it differs from what was last reported (also when it ran out)."""
        current = self.station.controller.advice()
        outbox = self.gateway.outbox
        if current == (outbox.load(ALERT_KEY) or NO_ADVICE):
            return
        event = {"kind": "ai_advice", "state": "cleared" if current == NO_ADVICE else "raised",
                 "watering": current["pump"], "ventilation": current["fan"]}
        if self.last and self.last[0] == current:
            event.update(self.last[1])
        self.report(event)
        outbox.save(ALERT_KEY, current)

    def _record(self, entry):
        if not self.log_path:
            return
        try:
            with open(self.log_path, "a", encoding="utf-8") as f:
                f.write(json.dumps(entry, ensure_ascii=False) + "\n")
        except OSError:
            log.exception("could not write %s", self.log_path)

    def run(self, stop):
        while not stop.wait(LOOP_S):
            try:
                self.step()
            except Exception:
                log.exception("AI advisor failed")


def build(cfg, gateway, station, report):
    """An Advisor from the gateway config, or None (with the reason logged) when the AI cannot be used. The gateway
    runs without it."""
    if "ai" not in cfg:
        log.info("AI advice is off: no [ai] section in the config")
        return None
    if station is None:
        log.warning("AI advice is off: it needs the pump and fan ([hardware] in the config)")
        return None
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        log.warning("AI advice is off: GEMINI_API_KEY is not set (README)")
        return None
    c = {**DEFAULTS, **cfg["ai"]}
    try:
        ask = gemini(c["model"], key, c["timeout_s"])
    except Exception:
        log.exception("AI advice is off: could not set up the Gemini client (is google-genai installed?)")
        return None
    log_path = c.get("log_path") or Path(cfg["outbox_path"]).with_name("ai_decisions.jsonl")
    log.info("AI advice: %s every %d s", c["model"], max(MIN_INTERVAL_S, c["interval_s"]))
    return Advisor(gateway, station, ask, c, report, log_path)


EXAMPLE = {  # a hot, drying afternoon
    "local_time": "14:00",
    "pots": [{"pot": 1, "plant": "Tomato",
              "optimal_ranges": {"soil_moisture_pct": [55, 75], "air_temp_c": [20, 30], "air_humidity_pct": [55, 75]},
              "readings": {"soil_moisture_pct": [[60, 68], [30, 64], [0, 59]], "air_temp_c": [[60, 27], [30, 29], [0, 31]],
                           "air_humidity_pct": [[60, 60], [30, 54], [0, 47]]}}],
    "tank_water_level_pct": [[60, 80], [0, 78]], "minutes_covered": 60, "pump_ran_seconds": 0, "fan_ran_share": 0.0,
    "advice_in_force": {"watering": "same", "ventilation": "same"},
}


def main():
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        sys.exit("set GEMINI_API_KEY first")
    began = time.monotonic()
    try:
        answers = gemini(DEFAULTS["model"], key, DEFAULTS["timeout_s"])(EXAMPLE)
    except Exception as e:
        sys.exit(f"the call failed: {e}")
    for name, a in answers.items():
        probabilities = ", ".join(f"{k} {v:.2f}" for k, v in sorted(a["probabilities"].items()))
        print(f"{name:12} {a['choice']:5} confidence {a['confidence']:.2f}  ({probabilities})")
    print(f"answered in {time.monotonic() - began:.1f} s")


if __name__ == "__main__":
    main()
