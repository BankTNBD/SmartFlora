// The pot cameras (ESP32-CAM) of a greenhouse. Each uploads under its own id; which pot it watches is chosen here on the
// dashboard (`node_id` of gateways/{gw}/cameras/{id}).

export interface Camera {
  id: string; // "cam-" + MAC
  nodeId: string | null; // the pot it watches; null = not paired yet
  image: { src: string; ts: Date } | null; // src is a data: URL
}

export const camTag = (c: Camera) => c.id.slice(-4).toUpperCase();

/** The camera watching a pot. Should two claim it (two people pairing at once), the one with the newer picture. */
export function cameraOfPot(cameras: Camera[], nodeId: string): Camera | null {
  const time = (c: Camera) => c.image?.ts.getTime() ?? 0;
  return cameras.filter((c) => c.nodeId === nodeId).sort((a, b) => time(b) - time(a))[0] ?? null;
}

/** "Picture from 3 min ago", with a warning once it is old. */
export function pictureAge(t: (k: string, p?: Record<string, number>) => string, now: number, ts: Date): string {
  const sec = Math.max(0, Math.round((now - ts.getTime()) / 1000));
  const age = sec < 120 ? t("cam_age", { s: sec }) : t("cam_age_min", { m: Math.round(sec / 60) });
  return sec > 300 ? `${age} · ${t("cam_stale")}` : age;
}
