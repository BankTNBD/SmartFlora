import { renderToString } from "react-dom/server";
import type { ReactElement } from "react";
import { describe, expect, it, vi } from "vitest";
import { TooltipProvider } from "@/components/ui/tooltip";

vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("@/lib/firebase", () => ({ db: null, auth: null, configured: true }));
vi.mock("@/lib/actions", () => ({ saveGatewayName: vi.fn(), saveLayout: vi.fn(), savePlant: vi.fn(), saveArchived: vi.fn(), saveMode: vi.fn(), sendCommand: vi.fn(), newCommandId: vi.fn(), savePlantType: vi.fn(), deletePlantType: vi.fn(), savePotName: vi.fn(), saveRange: vi.fn(), pairCamera: vi.fn(), deletePot: vi.fn() }));
const { ts } = vi.hoisted(() => ({ ts: new Date() }));
const mint = {
  id: "mint1", name: { th: "สะระแหน่", en: "" }, ranges: { soil: [40, 60], temp: [10, 35], hum: [50, 80], lux: [5000, 20000] },
  model: { shape: "herb", leaf: "#2e7d32", fruit: "#2e7d32" },
};
vi.mock("@/lib/farm", async () => {
  const { buildCatalog } = await import("@/lib/plants");
  return {
  usePlantTypes: () => ({ types: buildCatalog([mint] as never), error: null }),
  useGreenhouses: () => ({ greenhouses: [{ id: "gw-e45f011b7cc8", suffix: "7CC8", name: "Test house", layout: ["node-b"], positions: {}, desiredMode: "manual",
    tank: { ts, level: 12, distance: 36.2, tds: 415, faults: [] }, control: { ts, mode: "manual", pump: false, fan: true, pumpReason: "low_water" } }], events: [{ ts: new Date(), kind: "connected", n: 1 }], error: null, offline: false }),
  usePots: () => ({
    pots: { "gw-e45f011b7cc8": [
      { id: "node-a", name: null, plant: "Basil", ranges: { soil: [30, 40] }, archived: false, ts, readings: { soil_moisture_pct: 60, air_temp_c: 25 }, state: "online" },
      { id: "node-b", name: "Pot B", plant: "Tomato", ranges: {}, archived: false, ts, readings: null, state: "offline" },
      { id: "node-old", name: "Old test pot", plant: "Basil", ranges: {}, archived: true, ts, readings: null, state: "offline" },
    ] },
    events: [], error: null,
  }),
  useCommands: () => [],
  useControlHistory: () => ({ states: [
    { ts: new Date(Date.now() - 600_000), mode: "manual", pump: false, fan: false, pumpReason: null },
    { ts: new Date(Date.now() - 60_000), mode: "manual", pump: false, fan: true, pumpReason: null },
  ], error: null }),
  useAlertHistory: () => ({ alerts: [
    { id: "1", gateway: "gw-e45f011b7cc8", ts, kind: "pot_low", raised: true, nodeId: "node-b", metric: "soil", sensor: null, value: 41.5, limit: 55 },
    { id: "2", gateway: "gw-e45f011b7cc8", ts, kind: "water_low", raised: false, nodeId: null, metric: null, sensor: null, value: 60, limit: 20 },
  ], error: null }),
  useTankHistory: () => ({ samples: [], error: null }),
  useCameras: () => [
    { id: "cam-00000000aaaa", nodeId: "node-b", image: { src: "data:image/jpeg;base64,/9j/2Q==", ts } },
    { id: "cam-00000000bbbb", nodeId: null, image: null },
  ],
  useHistory: () => ({ samples: [{ ts: new Date(Date.now() - 60000), readings: { soil_moisture_pct: 58 } }, { ts, readings: { soil_moisture_pct: 60 } }], error: null }),
  };
});

import Dashboard from "./Dashboard";
import PlantSettings from "./PlantSettings";
import StationPanel from "./StationPanel";

// The app layout provides the tooltip context; so does every render here.
const render = (el: ReactElement) => renderToString(<TooltipProvider>{el}</TooltipProvider>);

// Renders the signed-in dashboard with fake Firestore data to catch runtime errors that typechecking cannot.
describe("Dashboard smoke render", () => {
  it("renders pots, ordering, ranges and history", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} initialPotId="node-b" />);
    expect(html).toContain("Test house");
    expect(html).toContain("Pot B");
    const grid = html.slice(html.indexOf("กระถางในโรงเรือนนี้"));
    expect(grid.indexOf("Pot B")).toBeLessThan(grid.indexOf("โหระพา")); // saved layout puts node-b before node-a
    expect(html).toContain("ประวัติเซนเซอร์");
    expect(html).toContain("ภาพกระถาง");
    expect(html).toContain("data:image/jpeg;base64,/9j/2Q==");
    expect(html).toContain("กระถางที่ซ่อนไว้ (1)"); // the archived pot is only offered for restoring
    expect(html).not.toContain("Old test pot"); // no card, alert or log line (the hidden list is collapsed)
    expect(html).not.toContain("DEMO");
  });

  it("shows a hint instead of pot details until a pot is clicked", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} />);
    expect(html).toContain("คลิกกระถางในฉาก 3 มิติ");
    expect(html).not.toContain("ประวัติเซนเซอร์");
    expect(html).not.toContain("ภาพกระถาง");
  });

  it("shows the water tank, TDS and the pump and fan, with a low-water warning", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} />);
    for (const text of ["ถังน้ำและอุปกรณ์", "ระดับน้ำในถัง", "ค่า TDS", "415", "ปั๊มน้ำ", "พัดลมระบายอากาศ", "น้ำเหลือน้อย", "ปั๊มถูกปิดเพราะน้ำในถังต่ำ"]) expect(html).toContain(text);
    expect(html.match(/role="switch"/g)).toHaveLength(2);
  });

  it("shows what the gateway recorded: alerts, and since when the fan runs", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} initialPotId="node-a" />);
    for (const text of ["ประวัติการแจ้งเตือน", "ความชื้นดินต่ำ 41.5 % (เกณฑ์ 55 %)", "ระดับน้ำกลับมาปกติ", "เปิดตั้งแต่", "ประวัติปั๊มและพัดลม"]) expect(html).toContain(text);
    expect(html.replaceAll("<!-- -->", "")).toContain("ต่ำสุด 58.0 · เฉลี่ย 59.0 · สูงสุด 60.0");
  });

  it("offers to delete an offline pot only", () => {
    expect(render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} initialPotId="node-b" />)).toContain("ลบกระถาง");
    expect(render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} initialPotId="node-a" />)).not.toContain("ลบกระถาง");
  });

  it("lists the cameras, the one without a node first", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} />).replaceAll("<!-- -->", "");
    expect(html).toContain("ยังไม่มี node เชื่อม");
    expect(html.indexOf("กล้อง BBBB")).toBeGreaterThan(-1);
    expect(html.indexOf("กล้อง BBBB")).toBeLessThan(html.indexOf("กล้อง AAAA"));
  });

  it("links to the plant types page", () => {
    const html = render(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} />);
    expect(html).toContain('href="/plants"');
  });

  it("shows live AI advice and normal fallback in auto mode", () => {
    const baseGh = {
      id: "gw-e45f011b7cc8", suffix: "7CC8", name: "Auto house", layout: [], positions: {}, desiredMode: "auto" as const,
      tank: { ts, level: 70, distance: 12, tds: 400, faults: [] },
    };
    const withAdvice = render(
      <StationPanel
        gh={{
          ...baseGh,
          control: {
            ts, mode: "auto", pump: true, fan: false, pumpReason: null,
            aiAdvice: { watering: "more", ventilation: "less", wateringConfidence: 0.85, ventilationConfidence: 0.72, model: "gemini-decision-1", at: ts },
          },
        }}
        lang="th"
        now={ts.getTime()}
      />,
    );
    const withAdviceClean = withAdvice.replaceAll("<!-- -->", "");
    for (const text of ["คำแนะนำ AI", "คำแนะนำ AI มีผล", "gemini-decision-1", "รดน้ำ: มากกว่าปกติ (มั่นใจ 85%)", "ระบายอากาศ: น้อยกว่าปกติ (มั่นใจ 72%)", "เริ่มรดน้ำเร็วขึ้นกว่าปกติ"])
      expect(withAdviceClean).toContain(text);

    const withoutAdvice = render(
      <StationPanel gh={{ ...baseGh, control: { ts, mode: "auto", pump: false, fan: false, pumpReason: null, aiAdvice: null } }} lang="en" now={ts.getTime()} />,
    );
    for (const text of ["AI advice", "Normal rules", "No AI advice in force"]) expect(withoutAdvice).toContain(text);
  });
});

describe("Plant settings page", () => {
  it("lists the built-in and custom types with their ranges and 3D model options", () => {
    const html = render(<PlantSettings user={{ email: "a@b.c", signOut: () => {} }} />);
    for (const name of ["มะเขือเทศ", "โหระพา", "ผักกาดหอม", "พริก", "สะระแหน่"]) expect(html).toContain(name);
    expect(html).toContain("ค่าเริ่มต้นของระบบ");
    expect(html).toContain("ลักษณะโมเดล 3 มิติ");
    expect(html).toContain('value="55"'); // Tomato's soil minimum
    expect(html).toContain("ใช้อยู่ 1 กระถาง"); // node-a uses Basil
  });
});
