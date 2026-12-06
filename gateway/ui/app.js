// The touchscreen page. Plain JavaScript, no build step. All text goes in with textContent (h() below), never as HTML.
"use strict";

const TEXT = {
  th: {
    overview: "ภาพรวม", pots: "กระถาง", alerts: "แจ้งเตือน", system: "ระบบ", settings: "ตั้งค่า",
    tank: "ถังน้ำ", level: "ระดับน้ำ", tds: "คุณภาพน้ำ (TDS)", tdsUnit: "ppm", noData: "ยังไม่มีข้อมูล",
    levelFault: "เซนเซอร์ระดับน้ำไม่ตอบสนอง", tdsFault: "เซนเซอร์ TDS ไม่ได้เชื่อมต่อ", stale: "ข้อมูลถังเก่าเกินไป",
    mode: "โหมดควบคุม", auto: "อัตโนมัติ", manual: "ควบคุมเอง", pump: "ปั๊มน้ำ", fan: "พัดลม", on: "เปิด", off: "ปิด",
    needManual: "สลับเป็น “ควบคุมเอง” เพื่อสั่งปั๊มและพัดลมด้วยมือ",
    reason_low_water: "ปั๊มหยุดเพราะน้ำในถังต่ำ", reason_max_runtime: "ปั๊มหยุดเพราะทำงานนานเกินกำหนด",
    reason_emergency_stop: "ปุ่มหยุดฉุกเฉินถูกกด ปั๊มและพัดลมปิดอยู่",
    estop: "ปุ่มหยุดฉุกเฉินถูกกด", waterLow: "สวิตช์ลูกลอยรายงานว่าน้ำต่ำ",
    aiAdvice: "AI แนะนำ", watering: "รดน้ำ", ventilation: "ระบายอากาศ", less: "น้อยลง", same: "ตามปกติ", more: "มากขึ้น",
    soil: "ความชื้นดิน", temp: "อุณหภูมิ", hum: "ความชื้นอากาศ", light: "แสง", online: "ออนไลน์", offline: "ขาดการติดต่อ",
    noPots: "ยังไม่มีกระถางส่งข้อมูล", secs: "วินาที", mins: "นาที", hours: "ชม.", days: "วัน",
    openProblems: "ปัญหาที่ยังเปิดอยู่", recent: "เหตุการณ์ล่าสุด", none: "ไม่มี", noAlerts: "ยังไม่มีเหตุการณ์",
    ip: "ที่อยู่ IP", uptime: "ทำงานมาแล้ว", mqtt: "MQTT (โหนด)", connected: "เชื่อมต่อ", disconnected: "ไม่เชื่อมต่อ",
    pending: "ข้อมูลรอส่งขึ้นคลาวด์", lastUpload: "ส่งขึ้นคลาวด์ล่าสุด", gatewayId: "รหัส gateway", frames: "รายการ", never: "ยังไม่เคย",
    linkOk: "เชื่อมต่อ", linkLost: "ไม่ได้รับข้อมูลจาก gateway", cloudBehind: "ข้อมูลค้างส่ง",
    locked: "ตั้งค่าถูกล็อก", enterPin: "ใส่ PIN เพื่อแก้ไขการตั้งค่า", wrongPin: "PIN ไม่ถูกต้อง", pinLocked: "ใส่ผิดหลายครั้ง รอ 1 นาที",
    noPin: "ยังไม่ได้ตั้ง PIN: รัน  python ui.py set-pin  บน Pi", unlock: "ปลดล็อก", cancel: "ยกเลิก", clear: "ลบ",
    save: "บันทึก", lockNow: "ล็อก", saved: "บันทึกแล้ว", restartNeeded: "ค่าที่บันทึกจะใช้หลังรีสตาร์ต gateway",
    restartNow: "รีสตาร์ตตอนนี้", restartAsk: "รีสตาร์ต gateway? ปั๊มและพัดลมจะปิดสักครู่", restarting: "กำลังรีสตาร์ต...",
    restartDone: "gateway กลับมาแล้ว", confirm: "ยืนยัน", unchanged: "ยังไม่ได้แก้อะไร", badValues: "มีค่าที่ไม่ถูกต้อง",
    section_tank: "ถังน้ำและเซนเซอร์", section_control: "การควบคุมปั๊ม", section_alerts: "การแจ้งเตือน",
    section_upload: "การส่งข้อมูลขึ้นคลาวด์", section_ai: "AI",
    metric_soil: "ความชื้นดิน", metric_temp: "อุณหภูมิ", metric_hum: "ความชื้นอากาศ",
    err_not_manual_mode: "อยู่ในโหมดอัตโนมัติ สั่งด้วยมือไม่ได้", err_low_water: "น้ำในถังต่ำ ปั๊มจึงไม่เปิด",
    err_emergency_stop: "ปุ่มหยุดฉุกเฉินถูกกดอยู่", err_actuator_fault: "สั่งรีเลย์ไม่สำเร็จ", err_expired: "คำสั่งหมดอายุ",
    err_login_required: "ต้องใส่ PIN ก่อน", err_generic: "ทำไม่สำเร็จ", err_network: "ติดต่อ gateway ไม่ได้",
  },
  en: {
    overview: "Overview", pots: "Pots", alerts: "Alerts", system: "System", settings: "Settings",
    tank: "Water tank", level: "Water level", tds: "Water quality (TDS)", tdsUnit: "ppm", noData: "No data yet",
    levelFault: "Level sensor not responding", tdsFault: "TDS sensor not connected", stale: "Tank reading is too old",
    mode: "Control mode", auto: "Automatic", manual: "Manual", pump: "Water pump", fan: "Fan", on: "On", off: "Off",
    needManual: "Switch to Manual to run the pump and fan by hand",
    reason_low_water: "Pump stopped: tank level is low", reason_max_runtime: "Pump stopped: it ran too long",
    reason_emergency_stop: "Emergency stop pressed: pump and fan are off",
    estop: "Emergency stop pressed", waterLow: "Float switch reports low water",
    aiAdvice: "AI advice", watering: "Watering", ventilation: "Ventilation", less: "less", same: "as usual", more: "more",
    soil: "Soil moisture", temp: "Temperature", hum: "Air humidity", light: "Light", online: "Online", offline: "Offline",
    noPots: "No pot has sent data yet", secs: "s", mins: "min", hours: "h", days: "d",
    openProblems: "Open problems", recent: "Recent events", none: "None", noAlerts: "No events yet",
    ip: "IP address", uptime: "Running for", mqtt: "MQTT (nodes)", connected: "Connected", disconnected: "Not connected",
    pending: "Waiting to upload", lastUpload: "Last upload", gatewayId: "Gateway id", frames: "items", never: "Never",
    linkOk: "Connected", linkLost: "No data from the gateway", cloudBehind: "Data waiting",
    locked: "Settings are locked", enterPin: "Enter the PIN to change settings", wrongPin: "Wrong PIN", pinLocked: "Too many tries, wait 1 minute",
    noPin: "No PIN set yet: run  python ui.py set-pin  on the Pi", unlock: "Unlock", cancel: "Cancel", clear: "Clear",
    save: "Save", lockNow: "Lock", saved: "Saved", restartNeeded: "Saved values apply after the gateway restarts",
    restartNow: "Restart now", restartAsk: "Restart the gateway? The pump and fan switch off for a moment.", restarting: "Restarting...",
    restartDone: "The gateway is back", confirm: "Confirm", unchanged: "Nothing changed", badValues: "Some values are not valid",
    section_tank: "Tank and sensors", section_control: "Pump control", section_alerts: "Alerts",
    section_upload: "Cloud upload", section_ai: "AI",
    metric_soil: "Soil moisture", metric_temp: "Temperature", metric_hum: "Air humidity",
    err_not_manual_mode: "Automatic mode: switch to Manual first", err_low_water: "Tank level is low, the pump stays off",
    err_emergency_stop: "Emergency stop is pressed", err_actuator_fault: "The relay did not switch", err_expired: "The command expired",
    err_login_required: "Enter the PIN first", err_generic: "That did not work", err_network: "Cannot reach the gateway",
  },
};
const KIND_EN = {
  pot_offline: "Pot offline", pot_sensor: "Pot sensor failed", tank_sensor: "Tank sensor failed", pot_low: "Pot value too low",
  pot_high: "Pot value too high", water_low: "Tank level low", tds_low: "TDS too low", tds_high: "TDS too high",
  emergency_stop: "Emergency stop", pump_max_runtime: "Pump stopped: ran too long", gateway_started: "Gateway started", ai_advice: "AI advice",
};
const TABS = ["overview", "pots", "alerts", "system", "settings"];
const POLL_MS = 2000;

const S = {
  state: null, link: false, tab: "overview", lang: localStorage.getItem("sf_lang") || "th", signature: "",
  config: null, draft: {}, errors: {}, sectionOpen: null, busy: false,
};

const t = (key) => TEXT[S.lang][key] ?? TEXT.th[key] ?? key;

// ---- small helpers ----------------------------------------------------------------------------------------------------

function h(tag, props, ...kids) {
  const el = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v === false || v == null) continue;
    if (k === "class") el.className = v;
    else if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v === true ? "" : v);
  }
  for (const kid of kids.flat()) if (kid != null && kid !== false) el.append(kid.nodeType ? kid : String(kid));
  return el;
}

function svg(tag, attrs, ...kids) {
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(attrs || {})) el.setAttribute(k, v);
  kids.forEach((k) => el.append(k));
  return el;
}

const fmt = (v, d = 0) => (v == null || Number.isNaN(v) ? "—" : Number(v).toFixed(d));
const $ = (id) => document.getElementById(id);

function ago(seconds) {
  if (seconds == null) return t("never");
  const [n, unit] = seconds < 90 ? [seconds, "secs"] : seconds < 5400 ? [Math.round(seconds / 60), "mins"]
    : seconds < 172800 ? [Math.round(seconds / 3600), "hours"] : [Math.round(seconds / 86400), "days"];
  return S.lang === "en" ? `${n} ${t(unit)} ago` : `${n} ${t(unit)}ที่แล้ว`;
}

function duration(seconds) {
  const d = Math.floor(seconds / 86400), hrs = Math.floor((seconds % 86400) / 3600), m = Math.floor((seconds % 3600) / 60);
  const part = (n, unit) => `${n} ${t(unit)}`;
  return d ? `${part(d, "days")} ${part(hrs, "hours")}` : hrs ? `${part(hrs, "hours")} ${part(m, "mins")}` : part(m, "mins");
}

function clock(ts) {
  const d = new Date(ts * 1000);
  return d.toLocaleTimeString(S.lang === "en" ? "en-GB" : "th-TH", { hour: "2-digit", minute: "2-digit" });
}

function toast(message, bad = false) {
  const el = $("toast");
  el.textContent = message;
  el.className = "toast" + (bad ? " bad" : "");
  el.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => { el.hidden = true; }, 3200);
}

async function api(method, path, body) {
  try {
    const res = await fetch(path, {
      method, cache: "no-store", credentials: "same-origin",
      headers: body === undefined ? {} : { "Content-Type": "application/json" },
      body: body === undefined ? undefined : JSON.stringify(body),
    });
    let data = {};
    try { data = await res.json(); } catch { /* an empty or broken body */ }
    return { ok: res.ok, status: res.status, data };
  } catch {
    return { ok: false, status: 0, data: { error: "network" } };
  }
}

function errorText(data) {
  return TEXT[S.lang]["err_" + (data && data.error)] ?? t("err_generic");
}

// ---- polling ----------------------------------------------------------------------------------------------------------

const VOLATILE = new Set(["now", "uptime_s", "last_upload_age_s", "age_s"]);

async function poll() {
  const r = await api("GET", "/api/state");
  S.link = r.ok;
  if (r.ok) {
    S.state = r.data;
    if (S.tab === "settings" && !r.data.auth.signed_in) S.config = null;
  }
  chrome();
  const signature = r.ok ? JSON.stringify(r.data, (k, v) => (VOLATILE.has(k) ? undefined : v)) : "lost";
  // Settings are redrawn only by the person's own taps, never by the poll: a stepper must not jump under a finger.
  if (S.tab !== "settings" && signature !== S.signature) {
    S.signature = signature;
    render();
  }
}

function chrome() {
  const s = S.state;
  $("clock").textContent = new Date().toLocaleTimeString(S.lang === "en" ? "en-GB" : "th-TH", { hour: "2-digit", minute: "2-digit" });
  const lost = !S.link;
  const behind = s && s.system.pending_frames > 200;
  $("link").querySelector(".dot").className = "dot " + (lost ? "bad" : behind ? "warn" : "ok");
  $("link-text").textContent = lost ? t("linkLost") : behind ? t("cloudBehind") : t("linkOk");
  const banner = $("banner");
  const problems = [];
  if (s && s.safety.estop) problems.push(t("estop"));
  else if (s && s.safety.water_low) problems.push(t("waterLow"));
  banner.hidden = !problems.length;
  banner.className = "banner bad";
  banner.textContent = problems.join(" · ");
  $("lang").textContent = S.lang === "th" ? "EN" : "ไทย";
  document.documentElement.lang = S.lang;
  const open = s ? s.alerts.open.length : 0;
  document.querySelectorAll("#tabs button").forEach((b) => {
    b.setAttribute("aria-selected", String(b.dataset.tab === S.tab));
    if (b.dataset.tab === "alerts") {
      b.textContent = t("alerts");
      if (open) b.append(h("span", { class: "count" }, open));
    }
  });
}

function buildTabs() {
  const nav = $("tabs");
  nav.textContent = "";
  for (const tab of TABS) {
    nav.append(h("button", { type: "button", role: "tab", "data-tab": tab, onclick: () => go(tab) }, t(tab)));
  }
}

function go(tab) {
  S.tab = tab;
  S.signature = "";
  buildTabs();
  if (tab === "settings") loadConfig();
  chrome();
  render();
}

function render() {
  const view = $("view");
  const top = view.scrollTop;
  view.textContent = "";
  if (!S.state) {
    view.append(h("div", { class: "card muted" }, S.link ? t("noData") : t("linkLost")));
    return;
  }
  const draw = { overview, pots, alerts, system, settings }[S.tab];
  view.append(draw());
  view.scrollTop = top;
}

// ---- overview ---------------------------------------------------------------------------------------------------------

function chart(series, cls) {
  const w = 300, hgt = 56;
  const pts = (series || []).filter((p) => p[1] != null);
  const box = svg("svg", { class: "chart " + cls, viewBox: `0 0 ${w} ${hgt}`, preserveAspectRatio: "none" });
  box.append(svg("line", { x1: 0, y1: hgt - 1, x2: w, y2: hgt - 1 }));
  if (pts.length < 2) return box;
  const lo = Math.min(...pts.map((p) => p[1])), hi = Math.max(...pts.map((p) => p[1]));
  const span = hi - lo || 1, t0 = pts[0][0], t1 = pts[pts.length - 1][0] || t0 + 1;
  const xy = pts.map((p) => `${(((p[0] - t0) / (t1 - t0 || 1)) * w).toFixed(1)},${(hgt - 6 - ((p[1] - lo) / span) * (hgt - 12)).toFixed(1)}`);
  box.append(svg("polyline", { points: xy.join(" ") }));
  return box;
}

function overview() {
  const { tank, control, safety } = S.state;
  const manual = control.mode === "manual";
  const level = tank ? tank.level_pct : null;
  const gauge = h("div", { class: "gauge" + (level != null && level < 20 ? " low" : "") + (!tank || tank.stale ? " stale" : "") },
    h("div", { class: "water", "data-h": level }));
  const tankCard = h("div", { class: "card" },
    h("h2", null, t("tank")),
    h("div", { class: "tank" }, gauge,
      h("div", { class: "stack" },
        h("div", null, h("div", { class: "muted" }, t("level")), h("div", { class: "big" }, fmt(level), h("small", null, "%"))),
        h("div", null, h("div", { class: "muted" }, t("tds")), h("div", { class: "big" }, fmt(tank && tank.tds_ppm), h("small", null, t("tdsUnit")))))),
    tank && tank.level_pct == null ? h("div", { class: "note bad" }, t("levelFault")) : null,
    tank && tank.tds_ppm == null ? h("div", { class: "note bad" }, t("tdsFault")) : null,
    tank && tank.stale ? h("div", { class: "note" }, t("stale")) : null,
    !tank ? h("div", { class: "muted" }, t("noData")) : null,
    h("div", { class: "muted" }, t("level")), chart(S.state.charts.level, ""),
    h("div", { class: "muted" }, t("tds")), chart(S.state.charts.tds, "warm"));
  const modeCard = h("div", { class: "card" },
    h("h2", null, t("mode")),
    h("div", { class: "seg" },
      ["auto", "manual"].map((m) => h("button", { type: "button", "aria-pressed": String(control.mode === m), onclick: () => setMode(m) }, t(m)))));
  const switches = ["pump", "fan"].map((a) => {
    const on = control[a] === "on";
    return h("button", { type: "button", class: "switch" + (on ? " on" : ""), disabled: !manual || safety.estop, onclick: () => toggle(a, !on) },
      t(a), h("span", { class: "state" }, on ? t("on") : t("off")));
  });
  const reason = control.pump_reason ? h("div", { class: "note bad" }, t("reason_" + control.pump_reason)) : null;
  const advice = control.ai_advice
    ? h("div", { class: "note ai" }, `${t("aiAdvice")}: ${t("watering")} ${t(control.ai_advice.watering)} · ${t("ventilation")} ${t(control.ai_advice.ventilation)}`) : null;
  const actCard = h("div", { class: "card stack" },
    h("div", { class: "grid" }, switches),
    !manual ? h("div", { class: "note" }, t("needManual")) : null, reason, advice);
  const root = h("div", { class: "grid" }, tankCard, h("div", { class: "stack" }, modeCard, actCard));
  // The water level is set through the CSSOM: the page's content-security-policy forbids style attributes in markup.
  root.querySelectorAll(".water").forEach((el) => { el.style.height = (Number(el.dataset.h) || 0) + "%"; });
  return root;
}

async function setMode(mode) {
  const r = await api("POST", "/api/mode", { mode });
  if (!r.ok) toast(errorText(r.data), true);
  poll();
}

async function toggle(actuator, on) {
  const r = await api("POST", "/api/actuator", { actuator, state: on ? "on" : "off" });
  if (!r.ok) toast(errorText(r.data), true);
  poll();
}

// ---- pots -------------------------------------------------------------------------------------------------------------

function pots() {
  const list = S.state.pots;
  if (!list.length) return h("div", { class: "card muted" }, t("noPots"));
  return h("div", { class: "grid pots" }, list.map((p) => {
    const cell = (label, value, digits, unit, range) => {
      const state = value == null || !range ? "" : value < range[0] ? " low" : value > range[1] ? " high" : "";
      return h("div", { class: "metric" + state }, h("div", { class: "v" }, fmt(value, digits), h("small", { class: "muted" }, value == null ? "" : " " + unit)), h("div", { class: "l" }, label));
    };
    const r = p.readings;
    return h("div", { class: "card pot" + (p.online ? "" : " offline") },
      h("h2", null, p.name, h("span", { class: "pill" }, h("span", { class: "dot " + (p.online ? "ok" : "bad") }), p.online ? t("online") : t("offline"))),
      h("div", { class: "muted" }, [p.plant, ago(p.age_s)].filter(Boolean).join(" · ")),
      h("div", { class: "metrics" },
        cell(t("soil"), r.soil_moisture_pct, 0, "%", p.ranges.soil), cell(t("temp"), r.air_temp_c, 1, "°C", p.ranges.temp),
        cell(t("hum"), r.air_humidity_pct, 0, "%", p.ranges.hum), cell(t("light"), r.light_lux, 0, "lx", null)));
  }));
}

// ---- alerts and system ------------------------------------------------------------------------------------------------

function alertText(item) {
  const e = item.event;
  if (S.lang === "th") return item.text.replace(/^[^\p{L}\p{N}]+/u, "");
  const who = e.node_id ? " " + e.node_id.slice(-4).toUpperCase() : "";
  return `${KIND_EN[e.kind] || e.kind}${who}${e.state === "cleared" ? " — resolved" : ""}`;
}

function alerts() {
  const { open, recent } = S.state.alerts;
  const row = (item) => h("div", { class: "item" },
    h("span", { class: "time" }, clock(item.ts)),
    h("span", { class: "dot " + (item.event.state === "raised" ? "bad" : "ok") }),
    h("span", null, alertText(item)));
  return h("div", { class: "stack" },
    h("div", { class: "card" }, h("h2", null, t("openProblems")), open.length ? h("div", { class: "list" }, open.map(row)) : h("div", { class: "muted" }, t("none"))),
    h("div", { class: "card" }, h("h2", null, t("recent")), recent.length ? h("div", { class: "list" }, recent.map(row)) : h("div", { class: "muted" }, t("noAlerts"))));
}

function system() {
  const { system: sys, gateway_id: id } = S.state;
  const kv = (k, v) => [h("dt", null, k), h("dd", null, v)];
  return h("div", { class: "card" }, h("h2", null, t("system")), h("dl", { class: "kv" },
    kv(t("gatewayId"), id), kv(t("ip"), sys.ip || "—"), kv(t("uptime"), duration(sys.uptime_s)),
    kv(t("mqtt"), sys.mqtt == null ? "—" : sys.mqtt ? t("connected") : t("disconnected")),
    kv(t("pending"), `${sys.pending_frames} ${t("frames")}`), kv(t("lastUpload"), ago(sys.last_upload_age_s))));
}

// ---- settings ---------------------------------------------------------------------------------------------------------

async function loadConfig() {
  S.config = null;
  S.draft = {};
  S.errors = {};
  const r = await api("GET", "/api/config");
  if (r.ok) S.config = r.data;
  if (S.tab === "settings") render();
}

function decimals(step) {
  const s = String(step || 1);
  return s.includes(".") ? s.split(".")[1].length : 0;
}

function valueOf(f) {
  const d = S.draft[f.section + "." + f.key];
  return d === undefined ? f.value : d;
}

function settings() {
  const s = S.state;
  if (!s.auth.signed_in) {
    return h("div", { class: "card stack" }, h("h2", null, t("locked")),
      !s.auth.pin_set ? h("div", { class: "note" }, t("noPin")) : h("div", { class: "muted" }, t("enterPin")),
      s.auth.pin_set ? h("button", { type: "button", class: "btn primary", onclick: askPin }, t("unlock")) : null);
  }
  if (!S.config) return h("div", { class: "card muted" }, t("noData"));
  const bySection = new Map();
  for (const f of S.config.fields) bySection.set(f.section, [...(bySection.get(f.section) || []), f]);
  const changed = Object.keys(S.draft).length;
  const wrap = h("div", { class: "stack" });
  if (S.config.restart_needed) {
    wrap.append(h("div", { class: "note" }, t("restartNeeded"), " ", h("button", { type: "button", class: "btn small", onclick: askRestart }, t("restartNow"))));
  }
  for (const [section, fields] of bySection) {
    wrap.append(h("div", { class: "card" }, h("h2", null, t("section_" + section)), fields.map(field)));
  }
  wrap.append(h("div", { class: "savebar" },
    h("button", { type: "button", class: "btn primary", disabled: !changed, onclick: saveConfig }, changed ? `${t("save")} (${changed})` : t("save")),
    h("button", { type: "button", class: "btn", onclick: signOut }, t("lockNow"))));
  return wrap;
}

function field(f) {
  const path = f.section + "." + f.key;
  const label = S.lang === "en" ? f.en : f.th;
  const error = S.errors[path];
  const body = f.kind === "choice" ? choiceControl(f, path) : f.kind === "multi" ? multiControl(f, path) : stepper(f, path);
  return h("div", { class: "field" + (S.draft[path] !== undefined ? " changed" : "") }, h("div", { class: "label" }, label), body,
    error ? h("div", { class: "err" }, error[S.lang] || error.en) : null);
}

function setDraft(f, path, value) {
  if (JSON.stringify(value) === JSON.stringify(f.value)) delete S.draft[path];
  else S.draft[path] = value;
  delete S.errors[path];
  render();
}

function stepper(f, path) {
  const d = decimals(f.step);
  const change = (steps) => {
    const next = Math.min(f.hi, Math.max(f.lo, Number(valueOf(f)) + steps * f.step));
    setDraft(f, path, Number(next.toFixed(d)));
  };
  return h("div", { class: "stepper" },
    h("button", { type: "button", class: "fast", onclick: () => change(-10) }, "−10"), h("button", { type: "button", onclick: () => change(-1) }, "−"),
    h("div", { class: "val" }, Number(valueOf(f)).toFixed(d), h("small", null, f.unit)),
    h("button", { type: "button", onclick: () => change(1) }, "+"), h("button", { type: "button", class: "fast", onclick: () => change(10) }, "+10"));
}

function choiceControl(f, path) {
  return h("div", { class: "seg" }, f.choices.map((c) => h("button", { type: "button", "aria-pressed": String(valueOf(f) === c), onclick: () => setDraft(f, path, c) }, t(c))));
}

function multiControl(f, path) {
  const current = valueOf(f);
  return h("div", { class: "seg" }, f.choices.map((c) => h("button", {
    type: "button", "aria-pressed": String(current.includes(c)),
    onclick: () => setDraft(f, path, f.choices.filter((x) => (x === c ? !current.includes(c) : current.includes(x)))),
  }, t("metric_" + c))));
}

async function saveConfig() {
  const values = {};
  for (const [path, v] of Object.entries(S.draft)) {
    const [section, key] = path.split(".");
    (values[section] = values[section] || {})[key] = v;
  }
  const r = await api("POST", "/api/config", { values });
  if (r.status === 401) { S.state.auth.signed_in = false; render(); return toast(t("err_login_required"), true); }
  if (!r.ok) {
    S.errors = r.data.errors || {};
    render();
    return toast(r.data.errors ? t("badValues") : errorText(r.data), true);
  }
  S.config = r.data;
  S.draft = {};
  S.errors = {};
  toast(t("saved"));
  render();
}

async function signOut() {
  await api("POST", "/api/logout", {});
  S.config = null;
  S.draft = {};
  await poll();
  S.signature = "";
  render();
}

// ---- dialogs ----------------------------------------------------------------------------------------------------------

function closeDialog() {
  $("overlay").hidden = true;
  $("overlay").textContent = "";
}

function askPin() {
  let pin = "";
  const dots = h("div", { class: "pin" });
  const message = h("div", { class: "muted" }, t("enterPin"));
  const paint = () => { dots.textContent = ""; for (let i = 0; i < Math.max(4, pin.length); i++) dots.append(h("span", { class: i < pin.length ? "on" : "" })); };
  const press = (d) => { if (pin.length < 8) { pin += d; paint(); } };
  const submit = async () => {
    const r = await api("POST", "/api/login", { pin });
    if (r.ok) { closeDialog(); await poll(); await loadConfig(); S.signature = ""; return render(); }
    pin = "";
    paint();
    message.textContent = r.data.error === "locked" ? t("pinLocked") : r.data.error === "no_pin" ? t("noPin") : t("wrongPin");
  };
  const keys = ["1", "2", "3", "4", "5", "6", "7", "8", "9"].map((d) => h("button", { type: "button", onclick: () => press(d) }, d));
  keys.push(h("button", { type: "button", class: "fn", onclick: () => { pin = ""; paint(); } }, t("clear")), h("button", { type: "button", onclick: () => press("0") }, "0"),
    h("button", { type: "button", class: "fn", onclick: submit }, t("unlock")));
  paint();
  $("overlay").textContent = "";
  $("overlay").append(h("div", { class: "dialog" }, h("h3", null, t("settings")), message, dots, h("div", { class: "pad" }, keys),
    h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: closeDialog }, t("cancel")))));
  $("overlay").hidden = false;
}

function askRestart() {
  const go = async () => {
    closeDialog();
    toast(t("restarting"));
    await api("POST", "/api/restart", {});
    // The service is gone for a few seconds; wait until it answers again.
    for (let i = 0; i < 60; i++) {
      await new Promise((r) => setTimeout(r, 1500));
      const r = await api("GET", "/api/state");
      if (r.ok && i > 1) { toast(t("restartDone")); S.state = r.data; return loadConfig(); }
    }
  };
  $("overlay").textContent = "";
  $("overlay").append(h("div", { class: "dialog" }, h("h3", null, t("restartNow")), h("p", null, t("restartAsk")),
    h("div", { class: "row" }, h("button", { type: "button", class: "btn", onclick: closeDialog }, t("cancel")),
      h("button", { type: "button", class: "btn danger", onclick: go }, t("confirm")))));
  $("overlay").hidden = false;
}

// ---- start ------------------------------------------------------------------------------------------------------------

// Text size: the kiosk screen reports a high resolution while the panel is small, so the page can be made bigger. The page sizes
// are all rem, so one number does it. Kept in the browser's own storage, so it survives restarts.
const ZOOMS = [1, 1.25, 1.5, 1.75, 2];
function applyZoom() {
  const z = ZOOMS.includes(S.zoom) ? S.zoom : 1;
  document.documentElement.style.setProperty("--zoom", String(z));
  $("zoom").textContent = z === 1 ? "A" : "A×" + z;
  layoutClasses();
}
// A screen mounted sideways (?rotate=1, 2 or 3): the page turns itself and the width and height swap for 1 and 3.
const ROTATE = Number(new URLSearchParams(location.search).get("rotate")) || 0;
if (ROTATE >= 1 && ROTATE <= 3) document.documentElement.classList.add("rot" + ROTATE);
function layoutClasses() {
  const z = ZOOMS.includes(S.zoom) ? S.zoom : 1;
  const sideways = ROTATE === 1 || ROTATE === 3;
  const w = sideways ? window.innerHeight : window.innerWidth;
  const h = sideways ? window.innerWidth : window.innerHeight;
  document.documentElement.classList.toggle("short", h / z <= 520);
  document.documentElement.classList.toggle("narrow", w / z <= 700);
}
window.addEventListener("resize", layoutClasses);
$("zoom").addEventListener("click", () => {
  S.zoom = ZOOMS[(ZOOMS.indexOf(S.zoom) + 1) % ZOOMS.length];
  localStorage.setItem("sf_zoom", String(S.zoom));
  applyZoom();
});
S.zoom = Number(localStorage.getItem("sf_zoom")) || 1;
applyZoom();
$("lang").addEventListener("click", () => {
  S.lang = S.lang === "th" ? "en" : "th";
  localStorage.setItem("sf_lang", S.lang);
  buildTabs();
  chrome();
  S.signature = "";
  render();
});
document.addEventListener("contextmenu", (e) => e.preventDefault());  // a long press on a touch screen is not a menu
buildTabs();
chrome();
poll();
setInterval(poll, POLL_MS);
setInterval(chrome, 15000);
