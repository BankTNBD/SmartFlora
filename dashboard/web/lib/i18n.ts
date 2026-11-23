// Bilingual dictionary; both languages must have identical keys (docs/design/DESIGN.md §6).
const th = {
  nav_overview: "ภาพรวม", nav_3d: "โรงเรือน 3 มิติ", nav_detail: "รายละเอียด",
  hero_title: "ระบบดูแลโรงเรือนอัจฉริยะสำหรับเกษตรกร",
  hero_desc: "SmartFlora ติดตามความชื้นดิน แสง อุณหภูมิ และความชื้นอากาศของพืชแต่ละต้น เพื่อให้เกษตรกรมีข้อมูลตัวเลขไว้ตัดสินใจ แทนการคาดเดา",
  ov_title: "ภาพรวมฟาร์ม", k_houses: "โรงเรือนทั้งหมด", k_pots: "กระถางทั้งหมด", k_alerts: "การแจ้งเตือนที่ยังไม่แก้ไข", k_soil: "ความชื้นดินเฉลี่ย",
  alerts_title: "การแจ้งเตือน", alerts_none: "ทุกอย่างปกติ ไม่มีการแจ้งเตือน",
  al_low: "ต่ำเกินไป", al_high: "สูงเกินไป", al_range: "ช่วงที่เหมาะสม", al_offline: "ไม่ได้รับข้อมูลจากเซนเซอร์โหนด",
  d3_title: "โรงเรือน 3 มิติ", tod_morning: "เช้า", tod_golden: "ยามเย็น", tod_dusk: "พลบค่ำ", d3_hint: "ลากเพื่อหมุน · เลื่อนเพื่อซูม · คลิกกระถางเพื่อเลือก",
  detail_title: "รายละเอียด", house: "โรงเรือน", pot: "กระถาง", gh_name: "ชื่อโรงเรือน", pot_name: "ชื่อกระถาง", crop: "พืช",
  pots_title: "กระถางในโรงเรือนนี้", pots_hint: "ลากการ์ดเพื่อจัดเรียง หรือใช้ปุ่มลูกศร ลำดับจะบันทึกและใช้ในฉาก 3 มิติ", no_pots: "ยังไม่มีกระถาง (โหนด) ในโรงเรือนนี้",
  move_left: "ย้ายไปก่อนหน้า", move_right: "ย้ายไปถัดไป", drag: "ลากเพื่อจัดเรียง",
  health_ok: "ปกติ", health_n: "{n} ค่าผิดปกติ", live: "ออนไลน์", offline: "ออฟไลน์", updated: "อัปเดตล่าสุด", never: "ยังไม่มีข้อมูล",
  m_soil: "ความชื้นดิน", m_temp: "อุณหภูมิอากาศ", m_hum: "ความชื้นอากาศ", m_lux: "ความเข้มแสง",
  st_ok: "อยู่ในช่วง", st_low: "ต่ำ", st_high: "สูง", st_none: "ไม่มีค่า", optimal: "ช่วงที่เหมาะสม",
  range_title: "ช่วงที่เหมาะสมของกระถางนี้", range_min: "ต่ำสุด", range_max: "สูงสุด", range_custom: "กำหนดเอง", range_default: "ตามพืช", range_reset: "ใช้ค่าตามพืช",
  range_invalid: "ค่าต้องอยู่ระหว่าง {min} ถึง {max} และต่ำสุดต้องน้อยกว่าสูงสุด",
  cam_title: "ภาพกระถาง", cam_none: "ยังไม่มีภาพจากกล้อง", cam_age: "ภาพเมื่อ {s} วินาทีที่แล้ว", cam_age_min: "ภาพเมื่อ {m} นาทีที่แล้ว", cam_stale: "ภาพเก่า ไม่อัปเดต",
  hist_title: "ประวัติเซนเซอร์", hist_1h: "1 ชั่วโมง", hist_6h: "6 ชั่วโมง", hist_24h: "24 ชั่วโมง", hist_none: "ยังไม่มีข้อมูลในช่วงนี้", hist_points: "{n} จุด", export: "ส่งออก CSV",
  log_title: "บันทึกเหตุการณ์", l_online: "เชื่อมต่อ Firestore แล้ว — {n} โรงเรือน", l_node: "{h} · {p}: เซนเซอร์โหนด{s}",
  sp_Tomato: "มะเขือเทศ", sp_Basil: "โหระพา", sp_Lettuce: "ผักกาดหอม", "sp_Chili pepper": "พริก",
  cap_soil: "ความชื้นดิน", save_error: "บันทึกไม่สำเร็จ: {e}",
  loading: "กำลังโหลดข้อมูล…", empty: "ยังไม่มีโรงเรือนใน Firestore — รอให้ gateway อัปโหลดข้อมูลชุดแรก",
  conn_error: "อ่านข้อมูลจาก Firestore ไม่ได้: {e}",
  foot: "SmartFlora · กลุ่ม Minion Split", csv_time: "เวลา",
  sign_in_title: "เข้าสู่ระบบ", sign_in_desc: "ใช้บัญชี Google ที่ได้รับอนุญาตเพื่อดูข้อมูลโรงเรือน", sign_in_btn: "เข้าสู่ระบบด้วย Google", sign_out: "ออกจากระบบ",
  checking_session: "กำลังตรวจสอบการเข้าสู่ระบบ…", config_missing: "ยังไม่ได้ตั้งค่า Firebase", config_missing_hint: "ตั้งค่า NEXT_PUBLIC_FIREBASE_* ในไฟล์ .env.local ตามตัวอย่างใน .env.example แล้วรันใหม่",
  no_access_title: "บัญชีนี้ไม่ได้รับอนุญาต", no_access_desc: "บัญชี {email} ไม่อยู่ในรายชื่อผู้ใช้ที่อนุญาต โปรดติดต่อผู้ดูแลระบบเพื่อขอสิทธิ์ หรือออกจากระบบแล้วใช้บัญชีอื่น",
};
const en: typeof th = {
  nav_overview: "Overview", nav_3d: "3D view", nav_detail: "Details",
  hero_title: "Smart greenhouse care for growers",
  hero_desc: "SmartFlora monitors soil moisture, light, temperature and air humidity for each plant, giving growers numbers to decide with instead of guesswork.",
  ov_title: "Farm overview", k_houses: "Greenhouses", k_pots: "Pots", k_alerts: "Active alerts", k_soil: "Avg. soil moisture",
  alerts_title: "Alerts", alerts_none: "All good — no active alerts",
  al_low: "too low", al_high: "too high", al_range: "optimal", al_offline: "no data from the sensor node",
  d3_title: "3D greenhouse", tod_morning: "Morning", tod_golden: "Golden hour", tod_dusk: "Dusk", d3_hint: "Drag to orbit · scroll to zoom · click a pot to select",
  detail_title: "Details", house: "Greenhouse", pot: "Pot", gh_name: "Greenhouse name", pot_name: "Pot name", crop: "Crop",
  pots_title: "Pots in this greenhouse", pots_hint: "Drag a card to reorder, or use the arrow buttons. The order is saved and used in the 3D scene.", no_pots: "No pots (nodes) in this greenhouse yet",
  move_left: "Move earlier", move_right: "Move later", drag: "Drag to reorder",
  health_ok: "Healthy", health_n: "{n} out of range", live: "Online", offline: "Offline", updated: "Last update", never: "No data yet",
  m_soil: "Soil moisture", m_temp: "Air temperature", m_hum: "Air humidity", m_lux: "Light intensity",
  st_ok: "in range", st_low: "low", st_high: "high", st_none: "no value", optimal: "Optimal",
  range_title: "Optimal ranges for this pot", range_min: "Min", range_max: "Max", range_custom: "custom", range_default: "plant default", range_reset: "Use plant default",
  range_invalid: "Values must be between {min} and {max}, and min must be below max.",
  cam_title: "Pot camera", cam_none: "No picture from the camera yet", cam_age: "Picture from {s} s ago", cam_age_min: "Picture from {m} min ago", cam_stale: "Old picture, not updating",
  hist_title: "Sensor history", hist_1h: "1 hour", hist_6h: "6 hours", hist_24h: "24 hours", hist_none: "No data in this period", hist_points: "{n} points", export: "Export CSV",
  log_title: "Event log", l_online: "Connected to Firestore — {n} greenhouses", l_node: "{h} · {p}: sensor node {s}",
  sp_Tomato: "Tomato", sp_Basil: "Basil", sp_Lettuce: "Lettuce", "sp_Chili pepper": "Chili pepper",
  cap_soil: "soil", save_error: "Could not save: {e}",
  loading: "Loading data…", empty: "No greenhouses in Firestore yet — waiting for the gateway's first upload",
  conn_error: "Cannot read from Firestore: {e}",
  foot: "SmartFlora · Group Minion Split", csv_time: "time",
  sign_in_title: "Sign in", sign_in_desc: "Use an authorised Google account to see the greenhouse data.", sign_in_btn: "Sign in with Google", sign_out: "Sign out",
  checking_session: "Checking your session…", config_missing: "Firebase is not configured", config_missing_hint: "Set NEXT_PUBLIC_FIREBASE_* in .env.local as shown in .env.example, then restart.",
  no_access_title: "This account is not allowed", no_access_desc: "{email} is not on the list of allowed users. Ask an administrator for access, or sign out and use another account.",
};

export const I18N = { th, en };
export type Lang = keyof typeof I18N;
export type Key = keyof typeof th;

export const translate = (lang: Lang, key: string, params?: Record<string, string | number>) => {
  let s: string = (I18N[lang] as Record<string, string>)[key] ?? key;
  for (const k in params) s = s.replace(`{${k}}`, String(params[k]));
  return s;
};
export const localeOf = (lang: Lang) => (lang === "th" ? "th-TH" : "en-GB");
