"""Alerts: what is wrong in the greenhouse, said once when it starts and once when it ends.

Every few seconds the readings the gateway holds are turned into conditions (an offline pot, dry soil, a low tank, ...).
A change that lasts `hold_s` becomes an `alert` uplink frame (the dashboard's history) and, with a [discord] section in
the config, a message from a Discord bot. Messages wait in the outbox database until Discord has taken them, so an
internet outage delays them instead of losing them.

Send a test message:  python alerts.py /etc/smartflora/gateway.toml
"""
import collections
import json
import logging
import queue
import sys
import time
import tomllib
import urllib.error
import urllib.request
import uuid

from control import FIELDS, LEVEL_STALE_S, NODE_STALE_S, pot_range

log = logging.getLogger("alerts")

CHECK_S = 5
RECENT_EVENTS = 30  # kept in memory for the touchscreen
# readings field -> the sensor behind it (contracts/common/common.schema.json `fault.sensor`)
SENSORS = {"soil_moisture_pct": "soil", "soil_temp_c": "ds18b20", "air_temp_c": "dht22", "air_humidity_pct": "dht22",
           "light_lux": "bh1750"}
METRICS = {"soil": ("ความชื้นดิน", "%"), "temp": ("อุณหภูมิอากาศ", "°C"), "hum": ("ความชื้นอากาศ", "%")}
ADVICE = {"less": "น้อยกว่าปกติ", "same": "ตามปกติ", "more": "มากกว่าปกติ"}
SENSOR_NAMES = {"soil": "เซนเซอร์ความชื้นดิน", "ds18b20": "DS18B20 (อุณหภูมิดิน)", "dht22": "AM2301/DHT21 (อากาศ)",
                "bh1750": "BH1750 (แสง)", "ultrasonic": "อัลตราโซนิก (ระดับน้ำ)", "tds": "TDS (คุณภาพน้ำ)"}
DEFAULTS = {"hold_s": 60, "repeat_s": 1800, "metrics": ["soil", "temp"], "low_water_pct": 20, "tds_min_ppm": 0,
            "tds_max_ppm": 1500}


class Condition:
    """One thing that can be wrong. `active` is None when it cannot be told now (the pot is offline, no data yet)."""

    def __init__(self, key, active, payload, hold=None, announce_end=True, repeat=None):
        self.key = key
        self.active = active
        self.payload = payload  # the alert frame's payload, without `state`
        self.hold = hold  # seconds the change must last; None: the configured hold_s
        self.announce_end = announce_end
        self.repeat = repeat  # seconds before the same problem is reported again; None: the configured repeat_s


def node_conditions(latest, offline, pots, types, now, started, cfg, ranges=True):
    """latest, offline: Gateway.node_readings(); pots, types: the station's; now, started: monotonic. `ranges` is False
    when the pots' optimal ranges are not known (a gateway without a station does not read them from the cloud)."""
    out = []
    for node_id in sorted(set(latest) | set(offline) | set(pots)):
        config = pots.get(node_id) or {}
        if config.get("archived"):
            continue
        at, readings = latest.get(node_id, (None, None))
        if node_id in offline:
            gone = True
        elif at is not None and now - at <= NODE_STALE_S:
            gone = False
        else:  # silent: only an alert once the gateway has been listening long enough to know
            gone = True if now - (started if at is None else at) > NODE_STALE_S else None
        out.append(Condition(f"pot_offline|{node_id}", gone, {"kind": "pot_offline", "node_id": node_id}))
        if gone is not False:
            readings = {}
        for field, sensor in SENSORS.items():
            if field in (readings or {}):
                out.append(Condition(f"pot_sensor|{node_id}|{field}", readings[field] is None,
                                     {"kind": "pot_sensor", "node_id": node_id, "sensor": sensor}))
        for metric in cfg["metrics"] if ranges else []:
            if metric not in FIELDS:
                continue
            value = (readings or {}).get(FIELDS[metric])
            low, high = pot_range(config, types, metric)
            for kind, limit in (("pot_low", low), ("pot_high", high)):
                active = None if value is None else (value < limit if kind == "pot_low" else value > limit)
                payload = {"kind": kind, "node_id": node_id, "metric": metric, "limit": limit}
                if value is not None:
                    payload["value"] = value
                out.append(Condition(f"{kind}|{node_id}|{metric}", active, payload))
    return out


def tank_conditions(tank, control, now, cfg):
    """tank: (monotonic time, readings) of the last sample, or None; control: the controller's snapshot."""
    readings = tank[1] if tank and now - tank[0] <= LEVEL_STALE_S else {}
    out = []

    def add(kind, active, value=None, limit=None, sensor=None):
        payload = {"kind": kind}
        for k, v in (("value", value), ("limit", limit), ("sensor", sensor)):
            if v is not None:
                payload[k] = v
        out.append(Condition(kind if sensor is None else f"{kind}|{sensor}", active, payload))

    for field, sensor in (("water_level_pct", "ultrasonic"), ("water_tds_ppm", "tds")):
        add("tank_sensor", readings[field] is None if field in readings else None, sensor=sensor)
    level, tds = readings.get("water_level_pct"), readings.get("water_tds_ppm")
    low = cfg["low_water_pct"]
    add("water_low", None if level is None else level < low, value=level, limit=low)
    if cfg["tds_max_ppm"]:
        add("tds_high", None if tds is None else tds > cfg["tds_max_ppm"], value=tds, limit=cfg["tds_max_ppm"])
    if cfg["tds_min_ppm"]:
        add("tds_low", None if tds is None else tds < cfg["tds_min_ppm"], value=tds, limit=cfg["tds_min_ppm"])
    # An event rather than a state: reported at once, and its end (the next time the pump starts) says nothing.
    # Every press and release is told at once, however soon after the last.
    out.append(Condition("emergency_stop", control.get("pump_reason") == "emergency_stop", {"kind": "emergency_stop"},
                         hold=0, repeat=0))
    out.append(Condition("pump_max_runtime", control.get("pump_reason") == "max_runtime", {"kind": "pump_max_runtime"},
                         hold=0, announce_end=False))
    return out


class Tracker:
    """Turns conditions into events. A change must last its hold time; the same problem is reported at most once in
    repeat_s, and its end only if its start was reported. What was reported is kept across restarts."""

    def __init__(self, outbox, hold_s, repeat_s):
        self.outbox = outbox
        self.hold_s = hold_s
        self.repeat_s = repeat_s
        self.state = outbox.load("alerts") or {}  # key -> {"active", "told", "at": when last reported (epoch s)}
        self.since = {}  # key -> monotonic time the pending change was first seen

    def update(self, conditions, mono, wall):
        """The payloads (with `state`) to report now."""
        events, changed = [], False
        for c in conditions:
            s = self.state.get(c.key) or {"active": False, "told": False, "at": None}
            if c.active is None or c.active == s["active"]:
                self.since.pop(c.key, None)
            else:
                since = self.since.setdefault(c.key, mono)
                if mono - since >= (self.hold_s if c.hold is None else c.hold):
                    del self.since[c.key]
                    s["active"] = c.active
                    if not c.active and s["told"]:
                        s["told"] = False
                        if c.announce_end:
                            events.append({**c.payload, "state": "cleared"})
                    self.state[c.key] = s
                    changed = True
            # Also reached later by a problem that came back too soon to be reported and then stayed.
            repeat = self.repeat_s if c.repeat is None else c.repeat
            if c.active and s["active"] and not s["told"] and (s["at"] is None or wall - s["at"] >= repeat):
                s["told"], s["at"] = True, wall
                self.state[c.key] = s
                events.append({**c.payload, "state": "raised"})
                changed = True
        if changed:
            self.outbox.save("alerts", self.state)
        return events


def number(v):
    return f"{v:,.0f}" if abs(v) >= 100 or v == int(v) else f"{v:.1f}"


def describe(event, pots):
    """One line of Thai for Discord. The dashboard writes its own text from the same payload."""
    kind, raised = event["kind"], event["state"] == "raised"
    node = event.get("node_id")
    if node:
        who = (pots.get(node) or {}).get("name") or f"กระถาง {node[-4:].upper()}"
    if kind == "gateway_started":
        return "🔵 gateway เริ่มทำงาน"
    if kind == "ai_advice":
        if not raised:
            return "🤖 AI: กลับไปใช้เกณฑ์รดน้ำและระบายอากาศตามปกติ"
        parts = []
        for field, name in (("watering", "รดน้ำ"), ("ventilation", "ระบายอากาศ")):
            sure = event.get(field + "_confidence")
            parts.append(name + ADVICE[event[field]] + ("" if sure is None else f" (มั่นใจ {sure:.0%})"))
        return "🤖 AI แนะนำ: " + " · ".join(parts)
    if kind == "pot_offline":
        return f"🔴 {who}: ขาดการติดต่อ" if raised else f"✅ {who}: กลับมาออนไลน์"
    if kind in ("pot_sensor", "tank_sensor"):
        what = SENSOR_NAMES[event["sensor"]]
        where = who if node else "ถังน้ำ"
        return f"🔴 {where}: {what} ใช้งานไม่ได้" if raised else f"✅ {where}: {what} กลับมาใช้งานได้"
    if kind in ("pot_low", "pot_high"):
        name, unit = METRICS[event["metric"]]
        if not raised:
            return f"✅ {who}: {name}กลับมาอยู่ในช่วง"
        word = "ต่ำ" if kind == "pot_low" else "สูง"
        return f"🟠 {who}: {name}{word} {number(event['value'])} {unit} (เกณฑ์ {number(event['limit'])} {unit})"
    if kind == "water_low":
        if not raised:
            return "✅ ถังน้ำ: ระดับน้ำกลับมาปกติ"
        return f"🔴 ถังน้ำ: น้ำเหลือน้อย {number(event['value'])} % (เกณฑ์ {number(event['limit'])} %)"
    if kind in ("tds_low", "tds_high"):
        if not raised:
            return "✅ ถังน้ำ: คุณภาพน้ำ (TDS) กลับมาปกติ"
        word = "ต่ำ" if kind == "tds_low" else "สูง"
        return f"🟠 ถังน้ำ: ค่า TDS {word}ผิดปกติ {number(event['value'])} ppm (เกณฑ์ {number(event['limit'])} ppm)"
    if kind == "emergency_stop":
        return "🛑 กดปุ่มหยุดฉุกเฉิน: ปิดปั๊มน้ำและพัดลมแล้ว" if raised else "✅ ปลดปุ่มหยุดฉุกเฉินแล้ว"
    if kind == "pump_max_runtime":
        return "🟠 ปั๊มน้ำถูกหยุดเพราะทำงานนานเกินกำหนด"
    return f"{kind}: {event['state']}"


class Discord:
    """Posts to one channel as a bot (REST only, so the bot needs no connection of its own). Messages queue in the
    outbox database; each has a nonce, so a retry soon after a lost answer is not posted twice."""

    API = "https://discord.com/api/v10/channels/{}/messages"
    LIMIT = 2000  # characters in a message
    QUEUE = 50  # messages kept while they cannot be sent; the oldest go first
    EXPIRE_S = 24 * 3600  # an alert older than this is no longer news
    CONFIG_RETRY_S = 900  # after Discord refused the token, channel or permission

    def __init__(self, token, channel_id, outbox, opener=urllib.request.urlopen, mono=time.monotonic, wall=time.time):
        self.url = self.API.format(channel_id)
        self.token = token
        self.outbox = outbox
        self.opener, self.mono, self.wall = opener, mono, wall
        self.retry_at = float("-inf")
        self.delay = 5

    def add(self, lines):
        """Queue the lines, in as few messages as hold them."""
        messages = []
        for line in lines:
            line = line[: self.LIMIT]
            if messages and len(messages[-1]) + 1 + len(line) <= self.LIMIT:
                messages[-1] += "\n" + line
            else:
                messages.append(line)
        queue = self.outbox.load("discord") or []
        queue += [{"at": self.wall(), "nonce": uuid.uuid4().hex[:25], "text": text} for text in messages]
        self.outbox.save("discord", queue[-self.QUEUE:])

    def post(self, text, nonce):
        """Send one message now. Raises urllib.error.HTTPError or OSError."""
        body = {"content": text, "nonce": nonce, "enforce_nonce": True,
                "allowed_mentions": {"parse": []}}  # a pot named "@everyone" must not ping anyone
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(), method="POST", headers={
            "Authorization": "Bot " + self.token, "Content-Type": "application/json",
            "User-Agent": "DiscordBot (https://smartflora.example, 1.0)",  # Discord blocks requests without this form
        })
        with self.opener(request, timeout=10):
            pass

    def send(self):
        """Send what is queued, oldest first, until it is empty or something says to wait."""
        while self.mono() >= self.retry_at:
            queue = self.outbox.load("discord") or []
            fresh = [m for m in queue if self.wall() - m["at"] <= self.EXPIRE_S]
            if len(fresh) != len(queue):
                log.warning("dropped %d Discord messages older than a day", len(queue) - len(fresh))
                self.outbox.save("discord", fresh)
            if not fresh:
                return
            try:
                self.post(fresh[0]["text"], fresh[0]["nonce"])
            except urllib.error.HTTPError as e:
                if e.code == 429:
                    self._wait(retry_after(e), "Discord rate limit")
                    return
                if e.code in (401, 403, 404):
                    self._wait(self.CONFIG_RETRY_S, f"Discord refused (HTTP {e.code}): check bot_token, channel_id and "
                                                    "that the bot may send messages in that channel")
                    return
                if e.code < 500:
                    log.error("dropped a message Discord rejects (HTTP %d)", e.code)
                else:
                    self._back_off(f"HTTP {e.code}")
                    return
            except OSError as e:  # no network, timeout
                self._back_off(e)
                return
            self.delay = 5
            self.outbox.save("discord", fresh[1:])

    def _wait(self, seconds, why):
        log.warning("%s; trying again in %.0f s", why, seconds)
        self.retry_at = self.mono() + seconds

    def _back_off(self, why):
        self._wait(self.delay, f"could not reach Discord ({why})")
        self.delay = min(self.delay * 2, 300)


def retry_after(error):
    """Seconds a 429 asks for."""
    try:
        return max(1.0, float(json.loads(error.read())["retry_after"]))
    except (ValueError, KeyError, TypeError, OSError):
        try:
            return max(1.0, float(error.headers["Retry-After"]))
        except (ValueError, KeyError, TypeError):
            return 60.0


class Alerter:
    def __init__(self, gateway, station=None, cfg=None, discord=None, title="SmartFlora"):
        self.cfg = {**DEFAULTS, **(cfg or {})}
        self.gateway = gateway
        self.station = station  # None on a gateway without tank, pump and fan
        self.discord = discord
        self.title = title
        self.tracker = Tracker(gateway.outbox, self.cfg["hold_s"], self.cfg["repeat_s"])
        self.started = gateway.mono()
        self.posted = queue.SimpleQueue()  # events other threads want reported
        self.recent = collections.deque(maxlen=RECENT_EVENTS)  # for the touchscreen: {ts, event, text}, oldest first

    def step(self):
        """Find what changed, queue it for the dashboard and Discord, and send what is waiting."""
        mono, wall = self.gateway.mono(), self.gateway.now().timestamp()
        latest, offline = self.gateway.node_readings()
        conditions, pots = [], {}
        if self.station:
            s = self.station.snapshot()
            pots = s["pots"]
            conditions += node_conditions(latest, offline, pots, s["types"], mono, self.started, self.cfg)
            conditions += tank_conditions(s["tank"], s["control"], mono, self.cfg)
        else:
            conditions += node_conditions(latest, offline, {}, {}, mono, self.started, self.cfg, ranges=False)
        events = self.tracker.update(conditions, mono, wall)
        while not self.posted.empty():
            events.append(self.posted.get())
        self.report(events, pots)
        if self.discord:
            self.discord.send()

    def post(self, event):
        """Report an event at the next step. Safe from any thread (the Discord queue is only touched by this one's)."""
        self.posted.put(event)

    def announce_start(self):
        """Says the service started (after a power cut, say), at most once in repeat_s so a restart loop stays quiet."""
        wall = self.gateway.now().timestamp()
        last = self.gateway.outbox.load("started_told")
        if last is None or wall - last >= self.cfg["repeat_s"]:
            self.gateway.outbox.save("started_told", wall)
            self.report([{"kind": "gateway_started", "state": "raised"}], {})

    def report(self, events, pots):
        if not events:
            return
        for event in events:
            log.info("alert: %s", event)
            self.gateway.outbox.add(self.gateway._frame("alert", self.gateway.now(), event))
            self.recent.append({"ts": self.gateway.now().timestamp(), "event": event, "text": describe(event, pots)})
        if self.discord:
            self.discord.add([f"**{self.title}**"] + [describe(e, pots) for e in events])

    def run(self, stop):
        self.announce_start()
        while not stop.wait(CHECK_S):
            try:
                self.step()
            except Exception:
                log.exception("alert check failed")


def build(cfg, gateway, station):
    """An Alerter from the gateway config. Discord is used only with both a bot_token and a channel_id."""
    d = cfg.get("discord", {})
    discord = None
    if d.get("bot_token") and d.get("channel_id"):
        discord = Discord(d["bot_token"], d["channel_id"], gateway.outbox)
    else:
        log.info("Discord messages are off: no [discord] bot_token and channel_id in the config")
    title = f"SmartFlora · {cfg['gateway_id'][-4:].upper()}"
    return Alerter(gateway, station, cfg.get("alerts"), discord, title)


def send_test(config_path):
    with open(config_path, "rb") as f:
        d = tomllib.load(f).get("discord", {})
    if not (d.get("bot_token") and d.get("channel_id")):
        sys.exit(f"{config_path} has no [discord] section with bot_token and channel_id")
    try:
        Discord(d["bot_token"], d["channel_id"], None).post("✅ SmartFlora: ทดสอบการแจ้งเตือนจาก gateway", uuid.uuid4().hex[:25])
    except urllib.error.HTTPError as e:
        sys.exit(f"Discord refused the message: HTTP {e.code} {e.read().decode(errors='replace')[:300]}")
    except OSError as e:
        sys.exit(f"could not reach Discord: {e}")
    print("sent")


if __name__ == "__main__":
    send_test(sys.argv[1] if len(sys.argv) > 1 else "/etc/smartflora/gateway.toml")
