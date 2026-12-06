"""The touchscreen's web page, served by the gateway itself: python's http.server, no extra dependencies.

A Chromium kiosk on the Pi shows http://localhost:8080 (kiosk/). The page reads the same objects the control loop uses,
so it works without internet, and it switches the pump and fan through Station.local_command(): the controller's own
rules (emergency stop, low water, longest run) apply exactly as for a command from the dashboard.

  GET  /api/state       what to show (readings, tank, pump and fan, alerts, system)
  POST /api/mode        {"mode": "auto" | "manual"}
  POST /api/actuator    {"actuator": "pump" | "fan", "state": "on" | "off"}
  POST /api/login       {"pin": "1234"}  -> a session cookie; the settings and a restart need it
  GET  /api/config      the settings (settings.py) with their limits
  POST /api/config      {"values": {"tank": {"water_temp_c": 28}}}  saved to overrides.json; they apply after a restart
  POST /api/restart     the service stops (the pump and fan go off first) and systemd starts it again

Bound to 127.0.0.1 by default: whoever stands at the screen may switch the pump and fan, and only a PIN opens the
settings. A PIN is set with `python ui.py set-pin /etc/smartflora/gateway.toml` and is stored hashed in ui.json. Bound to
another address ([ui] host), the PIN is needed for everything, and the service does not start without one.
"""
import getpass
import hashlib
import hmac
import ipaddress
import json
import logging
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
import tomllib
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

import settings
from control import ACTUATORS, LEVEL_STALE_S, MODES, NODE_STALE_S, pot_range

log = logging.getLogger("ui")

WEB_DIR = Path(__file__).resolve().parent / "ui"
STATIC = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/index.html": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}
MAX_BODY = 8192
PIN_RE = re.compile(r"^[0-9]{4,8}$")
LOCKOUT_TRIES, LOCKOUT_S = 5, 60
SESSION_S = 300  # a login ends after this long without use
SAMPLE_S = 5  # how often the history for the small charts is taken
HISTORY_POINTS = 720  # one hour
CHART_POINTS = 90  # what a chart gets
LOOPBACK = {"localhost", "127.0.0.1", "[::1]"}
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'",
}


# ---- the PIN -----------------------------------------------------------------------------------------------------------

def pin_path(config_path):
    return Path(config_path).with_name("ui.json")


def _scrypt(pin, salt):
    return hashlib.scrypt(pin.encode(), salt=salt, n=2**14, r=8, p=1, dklen=32)


def set_pin(path, pin):
    """Store a PIN (4 to 8 digits) hashed, replacing the one before. The file is private to the service user."""
    if not PIN_RE.match(pin):
        raise ValueError("the PIN must be 4 to 8 digits")
    salt = os.urandom(16)
    record = {"pin": {"salt": salt.hex(), "hash": _scrypt(pin, salt).hex()}}
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".ui-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(record, f)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def load_pin(path):
    """(salt, hash) as bytes, or None when no PIN is set or the file cannot be read."""
    try:
        with open(path, encoding="utf-8") as f:
            record = json.load(f)["pin"]
        return bytes.fromhex(record["salt"]), bytes.fromhex(record["hash"])
    except (OSError, ValueError, KeyError, TypeError):
        return None


class Sessions:
    """PIN logins: a random token in a cookie, ending after SESSION_S of no use. Five wrong PINs lock the login for a
    minute (for everyone: at a kiosk there is one screen, and over the LAN a guesser must not be able to use many)."""

    def __init__(self, pin_file, mono=time.monotonic):
        self.pin_file = pin_file
        self.mono = mono
        self.tokens = {}
        self.failures = 0
        self.locked_until = 0.0
        self.lock = threading.Lock()

    def has_pin(self):
        return load_pin(self.pin_file) is not None

    def login(self, pin):
        """(token, None), or (None, error code): no_pin, locked, wrong_pin."""
        with self.lock:
            now = self.mono()
            record = load_pin(self.pin_file)
            if record is None:
                return None, "no_pin"
            if now < self.locked_until:
                return None, "locked"
            ok = isinstance(pin, str) and PIN_RE.match(pin) and hmac.compare_digest(_scrypt(pin, record[0]), record[1])
            if not ok:
                self.failures += 1
                if self.failures >= LOCKOUT_TRIES:
                    self.failures, self.locked_until = 0, now + LOCKOUT_S
                    return None, "locked"
                return None, "wrong_pin"
            self.failures = 0
            token = secrets.token_urlsafe(32)
            self.tokens[token] = now + SESSION_S
            return token, None

    def valid(self, token):
        if not token:
            return False
        with self.lock:
            now = self.mono()
            for t in [t for t, until in self.tokens.items() if until < now]:
                del self.tokens[t]
            if token not in self.tokens:
                return False
            self.tokens[token] = now + SESSION_S
            return True

    def logout(self, token):
        with self.lock:
            self.tokens.pop(token, None)


# ---- requests ----------------------------------------------------------------------------------------------------------

@dataclass
class Request:
    method: str
    path: str
    host: str = "localhost:8080"
    origin: str | None = None
    content_type: str = ""
    cookie: str = ""
    body: bytes = b""


@dataclass
class Response:
    status: int = 200
    body: bytes = b""
    content_type: str = "application/json"
    headers: dict = field(default_factory=dict)


def reply(data, status=200, headers=None):
    return Response(status, json.dumps(data, separators=(",", ":")).encode(), "application/json", headers or {})


def error(status, code):
    return reply({"error": code}, status)


def host_name(host_header):
    """The host of a Host header without its port: 'localhost:8080' -> 'localhost', '[::1]:8080' -> '[::1]'."""
    host = (host_header or "").strip().lower()
    if host.startswith("["):
        return host[: host.find("]") + 1] if "]" in host else host
    return host.split(":")[0]


def is_loopback(host):
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return host == "localhost"


def local_address():
    """The Pi's address on the network, for the system page. Connecting a UDP socket sends nothing."""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("10.255.255.255", 1))
        return s.getsockname()[0]
    except OSError:
        return None
    finally:
        s.close()


class Ui:
    def __init__(self, cfg, base_cfg, config_path, gateway, station, alerter, restart, mqtt_connected=None):
        ui_cfg = cfg.get("ui") or {}
        self.bind = ui_cfg.get("host", "127.0.0.1")
        self.port = ui_cfg.get("port", 8080)
        self.lan = not is_loopback(self.bind)
        self.allowed_hosts = LOOPBACK | {h.lower() for h in ui_cfg.get("allowed_hosts", [])}
        self.cfg, self.base_cfg = cfg, base_cfg  # in force now, and the TOML alone
        self.config_path = config_path
        self.overrides_file = settings.overrides_path(config_path)
        self.gateway, self.station, self.alerter = gateway, station, alerter
        self.restart = restart
        self.mqtt_connected = mqtt_connected
        self.sessions = Sessions(pin_path(config_path), gateway.mono)
        self.started = gateway.mono()
        self.level, self.tds = deque(maxlen=HISTORY_POINTS), deque(maxlen=HISTORY_POINTS)
        self.server = None

    # -- what to show --

    def sample(self):
        """One point for the charts, from the tank sample the station holds."""
        tank = self.station.snapshot()["tank"]
        if tank is None or self.gateway.mono() - tank[0] > LEVEL_STALE_S:
            return
        t = time.time()
        for series, key in ((self.level, "water_level_pct"), (self.tds, "water_tds_ppm")):
            series.append((t, tank[1].get(key)))

    @staticmethod
    def chart(series):
        points = list(series)
        step = max(1, len(points) // CHART_POINTS)
        return [[round(t), v] for t, v in points[::step]]

    def state(self, authed):
        mono = self.gateway.mono()
        snap = self.station.snapshot()
        latest, offline = self.gateway.node_readings()
        control = snap["control"]
        tank = None
        if snap["tank"] is not None:
            at, readings = snap["tank"]
            tank = {"age_s": round(mono - at), "stale": mono - at > LEVEL_STALE_S, "level_pct": readings.get("water_level_pct"),
                    "distance_cm": readings.get("water_distance_cm"), "tds_ppm": readings.get("water_tds_ppm")}
        pots = []
        for node_id in sorted(set(latest) | set(snap["pots"])):
            config = snap["pots"].get(node_id) or {}
            if config.get("archived"):
                continue
            at, readings = latest.get(node_id, (None, {}))
            age = None if at is None else round(mono - at)
            pots.append({
                "node_id": node_id, "name": config.get("name") or f"กระถาง {node_id[-4:].upper()}",
                "plant": config.get("plant"), "age_s": age,
                "online": node_id not in offline and age is not None and age <= NODE_STALE_S,
                "readings": {k: readings.get(k) for k in ("soil_moisture_pct", "air_temp_c", "air_humidity_pct", "light_lux", "soil_temp_c")},
                "ranges": {m: list(pot_range(config, snap["types"], m)) for m in ("soil", "temp", "hum")},
            })
        recent = list(self.alerter.recent) if self.alerter else []
        open_problems = {}
        for item in recent:  # oldest first, so the last word on each problem wins
            e = item["event"]
            key = (e["kind"], e.get("node_id"), e.get("metric"), e.get("sensor"))
            # Some events are news, not a state that can end: they are in the list but never "open".
            if e["state"] == "raised" and e["kind"] not in ("gateway_started", "ai_advice", "pump_max_runtime"):
                open_problems[key] = item
            else:
                open_problems.pop(key, None)
        estop, water_low = self.gateway.node_safety()
        last_upload = getattr(self.gateway.outbox, "last_upload", None)
        return {
            "now": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "gateway_id": self.cfg.get("gateway_id"),
            "control": control,
            "tank": tank,
            "pots": pots,
            "alerts": {"open": list(open_problems.values()), "recent": recent[::-1][:20]},
            "safety": {"estop": estop, "water_low": water_low},
            "charts": {"level": self.chart(self.level), "tds": self.chart(self.tds)},
            "system": {
                "uptime_s": round(mono - self.started), "ip": local_address(), "pending_frames": self.gateway.outbox.pending(),
                "last_upload_age_s": None if last_upload is None else round(time.time() - last_upload),
                "mqtt": None if self.mqtt_connected is None else bool(self.mqtt_connected()),
            },
            "auth": {"signed_in": authed, "pin_set": self.sessions.has_pin(), "lan": self.lan},
        }

    def config_view(self):
        saved = settings.load_overrides(self.overrides_file, self.base_cfg)
        wanted = settings.apply(self.base_cfg, saved)
        fields = settings.describe(wanted)
        running = {(f["section"], f["key"]): f["value"] for f in settings.describe(self.cfg)}
        changed = any(running.get((f["section"], f["key"])) != f["value"] for f in fields)
        return {"fields": fields, "restart_needed": changed}

    # -- routes --

    def dispatch(self, req):
        resp = self._route(req)
        resp.headers = {**SECURITY_HEADERS, **resp.headers}
        return resp

    def _route(self, req):
        if host_name(req.host) not in self.allowed_hosts:
            return error(403, "bad_host")  # a page on another site pointed at this address (DNS rebinding)
        path = urlsplit(req.path).path
        if req.method == "GET" and path in STATIC:
            return self._static(path)
        token = self._token(req.cookie)
        authed = self.sessions.valid(token)
        if req.method == "POST":
            if req.origin is not None and urlsplit(req.origin).netloc.lower() != req.host.strip().lower():
                return error(403, "bad_origin")
            if not req.content_type.lower().startswith("application/json"):
                return error(415, "json_only")
            try:
                body = json.loads(req.body or b"{}")
            except ValueError:
                return error(400, "bad_json")
            if not isinstance(body, dict):
                return error(400, "bad_json")
        else:
            body = {}
        routes = {("GET", "/api/state"): self._state, ("GET", "/api/config"): self._config_get,
                  ("POST", "/api/mode"): self._mode, ("POST", "/api/actuator"): self._actuator,
                  ("POST", "/api/login"): self._login, ("POST", "/api/logout"): self._logout,
                  ("POST", "/api/config"): self._config_post, ("POST", "/api/restart"): self._restart}
        handler = routes.get((req.method, path))
        if handler is None:
            return error(404, "not_found")
        always_open = {"/api/login", "/api/logout"}
        needs_pin = path in ("/api/config", "/api/restart") or (self.lan and path not in always_open)
        if needs_pin and not authed:
            return error(401, "login_required")
        return handler(body, token, authed)

    @staticmethod
    def _token(cookie):
        for part in (cookie or "").split(";"):
            name, _, value = part.strip().partition("=")
            if name == "sf_session":
                return value
        return None

    @staticmethod
    def _static(path):
        name, kind = STATIC[path]
        try:
            return Response(200, (WEB_DIR / name).read_bytes(), kind)
        except OSError:
            return error(404, "not_found")

    def _state(self, body, token, authed):
        return reply(self.state(authed))

    def _mode(self, body, token, authed):
        mode = body.get("mode")
        if mode not in MODES or not self.station.set_mode_local(mode):
            return error(400, "bad_mode")
        return reply({"ok": True})

    def _actuator(self, body, token, authed):
        actuator, state = body.get("actuator"), body.get("state")
        if actuator not in ACTUATORS or state not in ("on", "off"):
            return error(400, "bad_request")
        code = self.station.local_command(actuator, state == "on")
        return reply({"ok": True}) if code is None else reply({"ok": False, "error": code}, 409)

    def _login(self, body, token, authed):
        new, code = self.sessions.login(body.get("pin"))
        if code:
            return reply({"ok": False, "error": code}, 403 if code == "locked" else 401)
        cookie = f"sf_session={new}; Path=/; HttpOnly; SameSite=Strict; Max-Age={SESSION_S}"
        return reply({"ok": True}, headers={"Set-Cookie": cookie})

    def _logout(self, body, token, authed):
        self.sessions.logout(token)
        return reply({"ok": True}, headers={"Set-Cookie": "sf_session=; Path=/; HttpOnly; SameSite=Strict; Max-Age=0"})

    def _config_get(self, body, token, authed):
        return reply(self.config_view())

    def _config_post(self, body, token, authed):
        saved = settings.load_overrides(self.overrides_file, self.base_cfg)
        wanted = settings.apply(self.base_cfg, saved)
        clean, errors = settings.validate(body.get("values"), wanted)
        if errors:
            return reply({"ok": False, "errors": errors}, 422)
        if clean:
            settings.save(self.overrides_file, settings.merge(saved, clean))
            log.info("settings saved: %s", ", ".join(f"{s}.{k}" for s, v in clean.items() for k in v))
        return reply({"ok": True, **self.config_view()})

    def _restart(self, body, token, authed):
        log.info("restart asked for on the touchscreen")
        threading.Timer(0.5, self.restart).start()  # after this answer has gone out
        return reply({"ok": True})

    # -- serving --

    def start(self):
        """Begin serving in the background; returns the port."""
        ui = self

        class Handler(BaseHTTPRequestHandler):
            timeout = 10  # a stalled client must not hold a thread

            def log_message(self, fmt, *args):
                log.debug("%s %s", self.address_string(), fmt % args)

            def _serve(self, method):
                try:
                    length = int(self.headers.get("Content-Length") or 0)
                except ValueError:
                    length = -1
                if not 0 <= length <= MAX_BODY:
                    return self._send(error(400 if length < 0 else 413, "bad_length"))
                body = self.rfile.read(length) if length else b""
                self._send(ui.dispatch(Request(method, self.path, self.headers.get("Host", ""), self.headers.get("Origin"),
                                               self.headers.get("Content-Type", ""), self.headers.get("Cookie", ""), body)))

            def _send(self, resp):
                self.send_response(resp.status)
                self.send_header("Content-Type", resp.content_type)
                self.send_header("Content-Length", str(len(resp.body)))
                for k, v in resp.headers.items():
                    self.send_header(k, v)
                self.end_headers()
                self.wfile.write(resp.body)

            def do_GET(self):
                self._serve("GET")

            def do_POST(self):
                self._serve("POST")

        self.server = ThreadingHTTPServer((self.bind, self.port), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        return self.port

    def run(self, stop):
        """Serve until the service stops, taking a point for the charts every few seconds."""
        self.start()
        log.info("touchscreen page on http://%s:%d", self.bind, self.port)
        while not stop.wait(SAMPLE_S):
            try:
                self.sample()
            except Exception:
                log.exception("could not sample the tank for the charts")
        self.server.shutdown()
        self.server.server_close()


def build(cfg, base_cfg, config_path, gateway, station, alerter, restart, mqtt_connected=None):
    """The page for this gateway, or None without a [ui] section, without a station (nothing to show or switch), or when
    it would be open on the network without a PIN."""
    if "ui" not in cfg:
        return None
    if station is None:
        log.warning("[ui] needs the [hardware] section (the tank, pump and fan): the touchscreen page is off")
        return None
    ui = Ui(cfg, base_cfg, config_path, gateway, station, alerter, restart, mqtt_connected)
    if ui.lan and not ui.sessions.has_pin():
        log.error("[ui] host %s is open to the network: set a PIN first (python ui.py set-pin %s); the page is off", ui.bind, config_path)
        return None
    if not ui.sessions.has_pin():
        log.warning("no PIN set: the settings stay locked (python ui.py set-pin %s)", config_path)
    return ui


def main(argv):
    if len(argv) >= 2 and argv[1] == "set-pin":
        config_path = argv[2] if len(argv) > 2 else "/etc/smartflora/gateway.toml"
        with open(config_path, "rb") as f:  # fails early when this is not a gateway config
            tomllib.load(f)
        pin = getpass.getpass("New PIN (4-8 digits): ")
        if pin != getpass.getpass("Again: "):
            sys.exit("the two PINs differ")
        try:
            set_pin(pin_path(config_path), pin)
        except ValueError as e:
            sys.exit(str(e))
        print(f"saved to {pin_path(config_path)}")
        return
    sys.exit("usage: python ui.py set-pin [/etc/smartflora/gateway.toml]")


if __name__ == "__main__":
    main(sys.argv)
