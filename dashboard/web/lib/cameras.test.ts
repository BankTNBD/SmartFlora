import { describe, expect, it } from "vitest";
import { cameraOfPot, pictureAge, type Camera } from "./cameras";

const cam = (id: string, nodeId: string | null, ms: number | null): Camera => ({ id, nodeId, image: ms === null ? null : { src: "", ts: new Date(ms) } });

describe("cameraOfPot", () => {
  it("finds the paired camera, preferring the newer picture when two claim the pot", () => {
    const list = [cam("cam-a", null, 5), cam("cam-b", "node-1", null), cam("cam-c", "node-1", 9), cam("cam-d", "node-2", 1)];
    expect(cameraOfPot(list, "node-1")?.id).toBe("cam-c");
    expect(cameraOfPot(list, "node-3")).toBeNull();
  });
});

describe("pictureAge", () => {
  it("counts seconds, then minutes, and marks an old picture", () => {
    const t = (k: string, p?: Record<string, number>) => k + (p ? ":" + Object.values(p)[0] : "");
    expect(pictureAge(t, 30_000, new Date(0))).toBe("cam_age:30");
    expect(pictureAge(t, 600_000, new Date(0))).toBe("cam_age_min:10 · cam_stale");
  });
});
