"""The settings the touchscreen may change, and how they reach the running gateway.

gateway.toml stays as the person who installed it wrote it (it also holds the passwords). What the screen changes goes
into overrides.json next to it, and `apply()` lays that over the TOML before anything is built from the config. Only the
fields listed in FIELDS can be set, each within its limits: the safety limits keep a ceiling and a floor, and the pins,
the driver, `require_water_level` and every password or token are not here at all.

A damaged or out-of-range overrides.json never stops the gateway: the bad entries are ignored and the TOML values stand.
"""
import copy
import json
import logging
import os
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

log = logging.getLogger("settings")

METRIC_CHOICES = ("soil", "temp", "hum")


@dataclass(frozen=True)
class Field:
    section: str
    key: str
    kind: str  # "int" | "float" | "choice" | "multi"
    default: object  # what the gateway uses when the config says nothing
    th: str
    en: str
    lo: float | None = None
    hi: float | None = None
    step: float | None = None
    unit: str = ""
    choices: tuple = ()

    @property
    def path(self):
        return f"{self.section}.{self.key}"


FIELDS = (
    Field("tank", "empty_distance_cm", "float", 40.0, "ระยะเซนเซอร์ถึงก้นถัง (ถังว่าง)", "Sensor to tank bottom (empty)", 10, 400, 1, "cm"),
    Field("tank", "full_distance_cm", "float", 8.0, "ระยะเซนเซอร์ถึงผิวน้ำ (ถังเต็ม)", "Sensor to water (full)", 2, 395, 1, "cm"),
    Field("tank", "water_temp_c", "float", 25.0, "อุณหภูมิน้ำ (ชดเชยค่า TDS)", "Water temperature (TDS compensation)", 0, 60, 1, "°C"),
    Field("tank", "tds_factor", "float", 1.0, "ตัวคูณปรับเทียบ TDS", "TDS calibration factor", 0.1, 5, 0.05),
    Field("tank", "sample_interval_s", "int", 5, "อ่านถังทุก", "Read the tank every", 1, 60, 1, "s"),
    Field("control", "default_mode", "choice", "manual", "โหมดเริ่มต้น", "Default mode", choices=("manual", "auto")),
    Field("control", "min_water_level_pct", "int", 10, "ปั๊มไม่ทำงานเมื่อน้ำต่ำกว่า", "Pump never runs below", 5, 50, 1, "%"),
    Field("control", "pump_max_on_s", "int", 60, "ปั๊มเปิดต่อเนื่องได้นานสุด", "Longest pump run", 5, 300, 5, "s"),
    Field("control", "pump_pulse_s", "int", 10, "รดน้ำครั้งละ (โหมดอัตโนมัติ)", "Auto watering pulse", 1, 300, 1, "s"),
    Field("control", "pump_rest_s", "int", 120, "พักระหว่างรอบรดน้ำ", "Rest between pulses", 10, 3600, 10, "s"),
    Field("alerts", "hold_s", "int", 60, "ปัญหาต้องคงอยู่นานเท่านี้จึงแจ้ง", "A problem must last this long", 10, 3600, 10, "s"),
    Field("alerts", "repeat_s", "int", 1800, "ไม่แจ้งปัญหาเดิมซ้ำภายใน", "Do not repeat a report within", 60, 86400, 60, "s"),
    Field("alerts", "low_water_pct", "int", 20, "แจ้งเมื่อน้ำต่ำกว่า", "Tank low alert below", 5, 80, 1, "%"),
    Field("alerts", "tds_min_ppm", "int", 0, "แจ้งเมื่อ TDS ต่ำกว่า (0 = ปิด)", "TDS low alert (0 = off)", 0, 5000, 10, "ppm"),
    Field("alerts", "tds_max_ppm", "int", 1500, "แจ้งเมื่อ TDS สูงกว่า (0 = ปิด)", "TDS high alert (0 = off)", 0, 5000, 10, "ppm"),
    Field("alerts", "metrics", "multi", ["soil", "temp"], "ตรวจกระถางเทียบช่วงที่เหมาะสม", "Pot checks against ranges", choices=METRIC_CHOICES),
    Field("upload", "telemetry_interval_s", "int", 30, "อัปโหลดข้อมูลขึ้นคลาวด์ทุก", "Upload to the cloud every", 5, 600, 5, "s"),
    Field("upload", "image_interval_s", "int", 60, "อัปโหลดภาพทุก", "Upload pictures every", 10, 3600, 10, "s"),
    Field("upload", "retention_days", "int", 90, "เก็บประวัติบนคลาวด์ (0 = ไม่ลบ)", "Keep history (0 = forever)", 0, 365, 1, "d"),
    Field("ai", "interval_s", "int", 1800, "ถาม AI ทุก", "Ask the AI every", 60, 86400, 60, "s"),
    Field("ai", "min_confidence", "float", 0.6, "ความมั่นใจขั้นต่ำของ AI", "AI minimum confidence", 0, 1, 0.05),
)
BY_PATH = {f.path: f for f in FIELDS}
BY_SECTION = {}
for _f in FIELDS:
    BY_SECTION.setdefault(_f.section, {})[_f.key] = _f


def overrides_path(config_path):
    return Path(config_path).with_name("overrides.json")


def value_of(cfg, field):
    """What the gateway uses for this field: the config's value, else the field's default."""
    return (cfg.get(field.section) or {}).get(field.key, field.default)


def _bad(th, en):
    return {"th": th, "en": en}


def check(field, v):
    """(clean value, None), or (None, error) when v is not an allowed value of the field."""
    if field.kind in ("int", "float"):
        if isinstance(v, bool) or not isinstance(v, (int, float)) or v != v:
            return None, _bad("ต้องเป็นตัวเลข", "Must be a number")
        if field.kind == "int":
            if v != int(v):
                return None, _bad("ต้องเป็นจำนวนเต็ม", "Must be a whole number")
            v = int(v)
        else:
            v = round(float(v), 4)
        if v < field.lo or v > field.hi:
            return None, _bad(f"ต้องอยู่ระหว่าง {field.lo:g} ถึง {field.hi:g}", f"Must be between {field.lo:g} and {field.hi:g}")
        return v, None
    if field.kind == "choice":
        if v not in field.choices:
            return None, _bad("ค่าที่เลือกไม่ถูกต้อง", "Not an allowed choice")
        return v, None
    if field.kind == "multi":
        if not isinstance(v, list) or any(x not in field.choices for x in v) or len(set(v)) != len(v):
            return None, _bad("ค่าที่เลือกไม่ถูกต้อง", "Not an allowed choice")
        return [x for x in field.choices if x in v], None  # in the fixed order
    raise ValueError(field.kind)


def apply(cfg, overrides):
    """A copy of the config with the overrides laid over it. `ai` values apply only where the config has an [ai]."""
    out = copy.deepcopy(cfg)
    for section, values in overrides.items():
        if section == "ai" and "ai" not in out:
            continue
        out.setdefault(section, {}).update(copy.deepcopy(values))
    return out


def _cross_errors(cfg):
    """Rules between fields, on the values that would be in force: {path: error}."""
    errors = {}
    v = lambda path: value_of(cfg, BY_PATH[path])
    if v("tank.full_distance_cm") > v("tank.empty_distance_cm") - 5:
        errors["tank.full_distance_cm"] = _bad("ต้องน้อยกว่าระยะถังว่างอย่างน้อย 5 ซม.", "Must be at least 5 cm less than the empty distance")
    if v("control.pump_pulse_s") > v("control.pump_max_on_s"):
        errors["control.pump_pulse_s"] = _bad("ต้องไม่เกินเวลาเปิดปั๊มนานสุด", "Must not exceed the longest pump run")
    low, high = v("alerts.tds_min_ppm"), v("alerts.tds_max_ppm")
    if low and high and low >= high:
        errors["alerts.tds_min_ppm"] = _bad("ต้องน้อยกว่าค่าสูงสุด", "Must be below the high limit")
    return errors


def validate(update, cfg):
    """update: {section: {key: value}} as sent by the screen. (clean update, errors {path: error}); the update is
    applied only when there are no errors."""
    clean, errors = {}, {}
    if not isinstance(update, dict):
        return {}, {"": _bad("รูปแบบข้อมูลไม่ถูกต้อง", "Malformed request")}
    for section, values in update.items():
        if not isinstance(values, dict):
            errors[str(section)] = _bad("รูปแบบข้อมูลไม่ถูกต้อง", "Malformed request")
            continue
        for key, raw in values.items():
            field = BY_SECTION.get(section, {}).get(key)
            if field is None or (section == "ai" and "ai" not in cfg):
                errors[f"{section}.{key}"] = _bad("แก้ค่านี้ไม่ได้", "This setting cannot be changed")
                continue
            v, err = check(field, raw)
            if err:
                errors[field.path] = err
            else:
                clean.setdefault(section, {})[key] = v
    if not errors:
        errors.update(_cross_errors(apply(cfg, clean)))
    return clean, errors


def load_overrides(path, cfg):
    """The saved overrides as {section: {key: value}}, with everything invalid dropped (see the module docstring)."""
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as e:
        log.warning("ignoring %s: %s", path, e)
        return {}
    clean, errors = validate(raw, cfg)
    if errors:
        # One bad entry could leave a half-applied, inconsistent set (pulse longer than the maximum run, say).
        log.warning("ignoring %s: %s", path, ", ".join(f"{k} ({e['en']})" for k, e in errors.items()))
        return {}
    return clean


def merge(old, new):
    out = copy.deepcopy(old)
    for section, values in new.items():
        out.setdefault(section, {}).update(values)
    return out


def save(path, overrides):
    """Atomically replace the file, keeping the one before it as <name>.bak. The file is private to the service user."""
    path = Path(path)
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".overrides-")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(overrides, f, indent=2, sort_keys=True)
            f.flush()
            os.fsync(f.fileno())
        os.chmod(tmp, 0o600)
        if path.exists():
            shutil.copy2(path, path.with_name(path.name + ".bak"))
        os.replace(tmp, path)
    except BaseException:
        if os.path.exists(tmp):
            os.unlink(tmp)
        raise


def describe(cfg):
    """The fields the screen shows, with the value in force: a list of dicts in display order."""
    out = []
    for f in FIELDS:
        if f.section == "ai" and "ai" not in cfg:
            continue
        out.append({"section": f.section, "key": f.key, "kind": f.kind, "value": value_of(cfg, f), "default": f.default,
                    "th": f.th, "en": f.en, "lo": f.lo, "hi": f.hi, "step": f.step, "unit": f.unit,
                    "choices": list(f.choices)})
    return out
