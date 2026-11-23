import { renderToString } from "react-dom/server";
import { describe, expect, it, vi } from "vitest";

vi.mock("next/dynamic", () => ({ default: () => () => null }));
vi.mock("@/lib/firebase", () => ({ db: null, auth: null, configured: true }));
vi.mock("@/lib/actions", () => ({ saveGatewayName: vi.fn(), saveLayout: vi.fn(), savePlant: vi.fn(), savePotName: vi.fn(), saveRange: vi.fn() }));
const ts = new Date();
vi.mock("@/lib/farm", () => ({
  useGreenhouses: () => ({ greenhouses: [{ id: "gw-e45f011b7cc8", suffix: "7CC8", name: "Test house", layout: ["node-b"] }], events: [{ ts: new Date(), kind: "connected", n: 1 }], error: null }),
  usePots: () => ({
    pots: { "gw-e45f011b7cc8": [
      { id: "node-a", name: null, plant: "Basil", ranges: { soil: [30, 40] }, ts, readings: { soil_moisture_pct: 60, air_temp_c: 25 }, state: "online" },
      { id: "node-b", name: "Pot B", plant: "Tomato", ranges: {}, ts, readings: null, state: "offline" },
    ] },
    events: [], error: null,
  }),
  useCamera: () => ({ src: "data:image/jpeg;base64,/9j/2Q==", ts }),
  useHistory: () => ({ samples: [{ ts: new Date(Date.now() - 60000), readings: { soil_moisture_pct: 58 } }, { ts, readings: { soil_moisture_pct: 60 } }], error: null }),
}));

import Dashboard from "./Dashboard";

// Renders the signed-in dashboard with fake Firestore data to catch runtime errors that typechecking cannot.
describe("Dashboard smoke render", () => {
  it("renders pots, ordering, ranges and history", () => {
    const html = renderToString(<Dashboard user={{ email: "a@b.c", signOut: () => {} }} />);
    expect(html).toContain("Test house");
    expect(html).toContain("Pot B");
    expect(html.lastIndexOf("Pot B")).toBeLessThan(html.lastIndexOf("โหระพา")); // saved layout puts node-b before node-a
    expect(html).toContain("ประวัติเซนเซอร์");
    expect(html).toContain("ภาพกระถาง");
    expect(html).toContain("data:image/jpeg;base64,/9j/2Q==");
    expect(html).not.toContain("DEMO");
    expect(html).not.toContain("กล้อง");
  });
});
