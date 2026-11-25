// The glazed gable roof of a greenhouse (docs/design/DESIGN.md §8.1): two panes from the ridge down to the eaves.
export const WALL = 2.2; // height of the walls (the eaves)
export const RIDGE = 3.4; // height of the ridge

/**
 * Where one roof pane goes, for a PlaneGeometry(slope, depth) that starts out in the XY plane. `side` is -1 for the
 * pane over the left wall and 1 for the right one. The pane is laid flat first and then tilted about the Z axis, so the
 * Euler order must apply X before Z (three.js "ZXY"); "YXZ" would leave it flat.
 */
export function roofPane(halfWidth: number, side: -1 | 1) {
  const rise = RIDGE - WALL;
  return {
    slope: Math.hypot(halfWidth, rise), // length of the pane
    order: "ZXY" as const,
    rotation: [-Math.PI / 2, 0, -side * Math.atan2(rise, halfWidth)] as const,
    position: [(side * halfWidth) / 2, (WALL + RIDGE) / 2, 0] as const,
  };
}
