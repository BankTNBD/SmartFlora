import * as THREE from "three";
import { describe, expect, it } from "vitest";
import { RIDGE, roofPane, WALL } from "./roof";

const HALF = 2.8, DEPTH = 5.6;

// Corners of a pane in the greenhouse's own space.
function corners(side: -1 | 1) {
  const p = roofPane(HALF, side);
  const m = new THREE.Mesh(new THREE.PlaneGeometry(p.slope, DEPTH));
  m.rotation.order = p.order;
  m.rotation.set(...p.rotation);
  m.position.set(...p.position);
  m.updateMatrixWorld(true);
  return [[-1, -1], [1, -1], [1, 1], [-1, 1]].map(([x, y]) => new THREE.Vector3((x * p.slope) / 2, (y * DEPTH) / 2, 0).applyMatrix4(m.matrixWorld).toArray().map((v) => Math.round(v * 100) / 100));
}

describe("roof panes", () => {
  it("slope from the ridge down to the eave of their own side, along the whole depth", () => {
    for (const side of [-1, 1] as const) {
      const c = corners(side);
      const xs = c.map((p) => p[0]), ys = c.map((p) => p[1]), zs = c.map((p) => p[2]);
      expect(Math.min(...ys)).toBeCloseTo(WALL);
      expect(Math.max(...ys)).toBeCloseTo(RIDGE);
      expect(side === 1 ? Math.min(...xs) : Math.max(...xs)).toBeCloseTo(0); // meets at the ridge
      expect(side === 1 ? Math.max(...xs) : Math.min(...xs)).toBeCloseTo(side * HALF); // ends on the wall
      expect(Math.min(...zs)).toBeCloseTo(-DEPTH / 2);
      expect(Math.max(...zs)).toBeCloseTo(DEPTH / 2);
    }
  });
  it("is not left flat", () => {
    const ys = corners(1).map((p) => p[1]);
    expect(new Set(ys).size).toBeGreaterThan(1);
  });
});
