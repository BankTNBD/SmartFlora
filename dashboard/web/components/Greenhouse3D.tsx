"use client";
// Three.js greenhouse scene, ported from dashboard/demo.html (docs/design/DESIGN.md §8).
import { Move, RotateCcw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import * as THREE from "three";
import { OrbitControls } from "three/examples/jsm/controls/OrbitControls.js";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { clampPos, gridSlot, overlaps, scaleFor, type Pos } from "@/lib/layout";
import { MAX_SCENE_POTS } from "@/lib/model";
import { roofPane } from "@/lib/roof";
import { cn } from "@/lib/utils";
import type { PlantModel, Shape } from "@/lib/plants";

/** One pot = one sensor node. */
export interface ScenePot {
  model: PlantModel; // shape and colours of the plant type
  soil: number | null;
  bad: number; // number of out-of-range values
  pos: Pos | null; // saved place on the floor; null = the automatic grid
}

/** One greenhouse = one gateway. Pots are drawn in array order. */
export interface SceneHouse {
  label: string;
  pots: ScenePot[];
  lux: number | null; // light the greenhouse sees, to dim the sun when it is dark
}

interface Props {
  houses: SceneHouse[];
  current: number; // selected greenhouse
  currentPot: number; // selected pot in it, -1 for none
  caption: string;
  onSelect: (house: number, pot: number) => void;
  onMove: (house: number, positions: Pos[]) => void; // a pot was moved: the places of all pots in that greenhouse
  onReset: (house: number) => void; // back to the automatic grid
  text: { morning: string; golden: string; dusk: string; hint: string; edit: string; done: string; reset: string; editHint: string };
}

type Tod = "morning" | "golden" | "dusk";
const TOD = {
  morning: { bg: "#eaf2f8", hs: "#f0f8ff", hg: "#8fa18d", hi: 0.85, ac: "#e8f4f8", ai: 0.45, sp: [12, 11, -5], sc: "#fffcf0", si: 1.45, fp: [-6, 7, 8], fc: "#c2dfcc", fi: 0.5 },
  golden: { bg: "#eef2f2", hs: "#fff8ee", hg: "#94826b", hi: 0.85, ac: "#ffecd0", ai: 0.4, sp: [10, 14, 8], sc: "#fff2db", si: 1.55, fp: [-8, 6, -8], fc: "#e8b88d", fi: 0.65 },
  dusk: { bg: "#1c1e28", hs: "#363a4f", hg: "#2a221b", hi: 0.65, ac: "#302d3d", ai: 0.35, sp: [8, 12, 6], sc: "#9bb8e5", si: 0.5, fp: [-8, 6, -8], fc: "#534e68", fi: 0.4 },
} as const;

type LeafMats = Map<string, { m: THREE.MeshStandardMaterial; base: THREE.Color }>;
interface BuiltPot {
  holder: THREE.Group; // positioned pot
  plant: THREE.Group;
  mats: LeafMats; // per pot, so stress colour tints only this plant
  phase: number;
  scale: number;
  ring: THREE.Mesh; // shown while this pot is selected
  home: Pos; // its slot in the automatic grid
  k: number; // scale of the pot, which shrinks when there are many
  override: Pos | null; // where it was just dropped, until the saved position arrives
  overrideAt: number;
}

/** A pot being dragged across the floor. */
interface Drag {
  b: Built;
  i: number;
  off: Pos; // from the pointer to the pot's centre
  from: Pos;
  pos: Pos;
  moved: boolean;
}
interface Built {
  g: THREE.Group;
  index: number;
  pots: BuiltPot[];
  disposables: { dispose(): void }[];
  ring: THREE.Mesh;
  lant: THREE.Group;
}

const W = 5.6, D = 5.6, H = 2.2, RH = 3.4, hw = W / 2, hd = D / 2, SPACING = 7.2;

export default function Greenhouse3D({ houses, current, currentPot, caption, onSelect, onMove, onReset, text }: Props) {
  const hostRef = useRef<HTMLDivElement>(null);
  const capRef = useRef<HTMLDivElement>(null);
  const [tod, setTod] = useState<Tod>("golden");
  const [editing, setEditing] = useState(false); // drag pots to place them
  // Live values the render loop reads every frame; the scene itself is rebuilt only when `layoutKey` changes.
  const live = useRef({ houses, current, currentPot, caption, onSelect, onMove, tod, editing });
  useEffect(() => {
    live.current = { houses, current, currentPot, caption, onSelect, onMove, tod, editing };
  });
  const layoutKey = houses.map((h) => `${h.label}|${h.pots.map((p) => `${p.model.shape}${p.model.leaf}${p.model.fruit}`).join(",")}`).join("\n");
  const api = useRef<{ rebuild: (key: string) => void; setTod: (k: Tod) => void } | null>(null);

  useEffect(() => {
    const host = hostRef.current;
    if (!host) return;
    const renderer = new THREE.WebGLRenderer({ antialias: true });
    renderer.setPixelRatio(Math.min(devicePixelRatio, 2));
    renderer.shadowMap.enabled = true;
    renderer.shadowMap.type = THREE.PCFSoftShadowMap;
    host.prepend(renderer.domElement);
    const scene = new THREE.Scene();
    const camera = new THREE.PerspectiveCamera(40, 1, 0.1, 200);
    const controls = new OrbitControls(camera, renderer.domElement);
    Object.assign(controls, { enableDamping: true, dampingFactor: 0.07, maxPolarAngle: Math.PI / 2.2, minDistance: 3.5, maxDistance: 60 });

    const hemi = new THREE.HemisphereLight(), amb = new THREE.AmbientLight(), sun = new THREE.DirectionalLight(), fill = new THREE.DirectionalLight();
    sun.castShadow = true;
    sun.shadow.mapSize.set(2048, 2048);
    Object.assign(sun.shadow.camera, { near: 0.5, far: 60 });
    sun.shadow.normalBias = 0.025;
    scene.add(hemi, amb, sun, sun.target, fill, fill.target);

    let sunBase = 1.55;
    let built: Built[] = [];
    let drag: Drag | null = null;
    let builtKey: string | null = null;
    let currentTod: Tod = live.current.tod;
    const applyTod = (k: Tod) => {
      currentTod = k;
      const c = TOD[k];
      scene.background = new THREE.Color(c.bg);
      hemi.color.set(c.hs); hemi.groundColor.set(c.hg); hemi.intensity = c.hi;
      amb.color.set(c.ac); amb.intensity = c.ai;
      sun.position.set(c.sp[0], c.sp[1], c.sp[2]); sun.color.set(c.sc); sunBase = c.si;
      fill.position.set(c.fp[0], c.fp[1], c.fp[2]); fill.color.set(c.fc); fill.intensity = c.fi;
      built.forEach((b) => (b.lant.visible = k === "dusk"));
    };

    const matCache = new Map<string, THREE.MeshStandardMaterial>();
    const M = (c: string, r = 0.85) => {
      const k = c + "/" + r;
      let m = matCache.get(k);
      if (!m) { m = new THREE.MeshStandardMaterial({ color: c, roughness: r }); matCache.set(k, m); }
      return m;
    };
    const mesh = (geo: THREE.BufferGeometry, mat: THREE.Material, x = 0, y = 0, z = 0) => {
      const m = new THREE.Mesh(geo, mat);
      m.position.set(x, y, z);
      m.castShadow = m.receiveShadow = true;
      return m;
    };
    const white = Object.assign(new THREE.MeshStandardMaterial({ color: "#ffffff", roughness: 0.35 }), { emissive: new THREE.Color("#ffffff"), emissiveIntensity: 0.35 });
    const glass = new THREE.MeshPhysicalMaterial({ color: "#dff1ff", transparent: true, opacity: 0.16, roughness: 0.05, side: THREE.DoubleSide, depthWrite: false });
    const goldMat = new THREE.MeshBasicMaterial({ color: "#d49f3e", side: THREE.DoubleSide, transparent: true, opacity: 0.9 });
    const shadowFloor = new THREE.Mesh(new THREE.PlaneGeometry(200, 200), new THREE.ShadowMaterial({ opacity: 0.18 }));
    shadowFloor.rotation.x = -Math.PI / 2; shadowFloor.position.y = -0.21; shadowFloor.receiveShadow = true;
    scene.add(shadowFloor);

    // procedural plants; leaf materials are per greenhouse so stress colour can be tinted per house
    const leaf = (mats: LeafMats, len: number, wid: number, col: string) => {
      let e = mats.get(col);
      if (!e) { e = { m: M(col, 0.7).clone(), base: new THREE.Color(col) }; mats.set(col, e); }
      const g = new THREE.SphereGeometry(1, 10, 8);
      g.scale(len, 0.05, wid);
      return new THREE.Mesh(g, e.m);
    };
    const rosette = (mats: LeafMats, group: THREE.Group, count: number, len: number, wid: number, tilt: number, y: number, col: string, off = 0) => {
      for (let i = 0; i < count; i++) {
        const p = new THREE.Group();
        p.rotation.y = off + (i / count) * Math.PI * 2;
        const l = leaf(mats, len, wid, col);
        l.position.x = len * 0.9; l.rotation.z = tilt; l.castShadow = true;
        p.add(l); p.position.y = y; group.add(p);
      }
    };
    const stem = (group: THREE.Group, h: number) => group.add(mesh(new THREE.CylinderGeometry(0.03, 0.045, h, 8), M("#5b7f3b"), 0, h / 2, 0));
    const lighter = (c: string, k: number) => "#" + new THREE.Color(c).lerp(new THREE.Color("#ffffff"), k).getHexString();
    const PLANTS: Record<Shape, (mats: LeafMats, g: THREE.Group, m: PlantModel) => void> = {
      fruiting: (mats, g, m) => {
        stem(g, 0.9);
        [0.35, 0.55, 0.75, 0.9].forEach((y, i) => rosette(mats, g, 4, 0.3, 0.13, 0.5, y, m.leaf, i));
        for (let i = 0; i < 5; i++) { const a = i * 1.3; g.add(mesh(new THREE.SphereGeometry(0.09, 12, 10), M(m.fruit, 0.45), Math.cos(a) * 0.25, 0.45 + i * 0.08, Math.sin(a) * 0.25)); }
      },
      herb: (mats, g, m) => {
        stem(g, 0.45);
        [0.12, 0.25, 0.38].forEach((y, i) => rosette(mats, g, 6, 0.25 - 0.03 * i, 0.17 - 0.02 * i, 0.35 + 0.12 * i, y, m.leaf, i * 0.5));
      },
      rosette: (mats, g, m) => {
        [0, 0.07, 0.14].forEach((y, i) => rosette(mats, g, 8, 0.32 - 0.05 * i, 0.2 - 0.03 * i, 0.18 + 0.2 * i, y + 0.02, lighter(m.leaf, 0.12 * i), i * 0.4));
      },
      pod: (mats, g, m) => {
        stem(g, 0.8);
        [0.3, 0.5, 0.7].forEach((y, i) => rosette(mats, g, 4, 0.22, 0.08, 0.45, y, m.leaf, i));
        for (let i = 0; i < 5; i++) {
          const a = i * 1.26, c = mesh(new THREE.ConeGeometry(0.04, 0.22, 8), M(m.fruit, 0.4), Math.cos(a) * 0.18, 0.42 + i * 0.06, Math.sin(a) * 0.18);
          c.rotation.x = Math.PI; g.add(c);
        }
      },
    };

    // one white greenhouse: slab, frame, glazed walls and gable roof, with one pot per sensor node
    const makeHouse = (h: SceneHouse, index: number): Built => {
      const g = new THREE.Group();
      const b: Built = { g, index, pots: [], disposables: [], ring: null as unknown as THREE.Mesh, lant: null as unknown as THREE.Group };
      g.userData.index = index;
      const bar = (x1: number, y1: number, z1: number, x2: number, y2: number, z2: number, t = 0.07) => {
        const a = new THREE.Vector3(x1, y1, z1), c = new THREE.Vector3(x2, y2, z2);
        const m = mesh(new THREE.BoxGeometry(t, t, a.distanceTo(c)), white);
        m.position.copy(a).add(c).multiplyScalar(0.5); m.lookAt(c); g.add(m);
      };
      const pane = (w: number, hh: number, x: number, y: number, z: number, ry = 0) => {
        const m = new THREE.Mesh(new THREE.PlaneGeometry(w, hh), glass);
        m.position.set(x, y, z); m.rotation.y = ry; g.add(m);
      };
      g.add(mesh(new THREE.BoxGeometry(W + 0.5, 0.2, D + 0.5), M("#fafafa", 0.9), 0, -0.1, 0));
      for (let i = 0; i < 7; i++) for (let j = 0; j < 7; j++) if ((i + j) % 2 === 0) g.add(mesh(new THREE.BoxGeometry(0.78, 0.012, 0.78), M("#e6e8e6", 0.9), -2.4 + i * 0.8, 0.006, -2.4 + j * 0.8));
      [-hw, 0, hw].forEach((x) => [-hd, -hd / 3, hd / 3, hd].forEach((z) => { if (x === 0 && z !== -hd && z !== hd) return; g.add(mesh(new THREE.BoxGeometry(0.08, H, 0.08), white, x, H / 2, z)); }));
      bar(-hw, H, -hd, -hw, H, hd); bar(hw, H, -hd, hw, H, hd); bar(0, RH, -hd, 0, RH, hd, 0.09);
      [-hd, -hd / 3, hd / 3, hd].forEach((z) => { bar(-hw, H, z, 0, RH, z); bar(hw, H, z, 0, RH, z); bar(-hw, H, z, hw, H, z, 0.05); });
      bar(-hw, 0.9, -hd, -hw, 0.9, hd, 0.04); bar(hw, 0.9, -hd, hw, 0.9, hd, 0.04);
      pane(D, H, -hw, H / 2, 0, Math.PI / 2); pane(D, H, hw, H / 2, 0, Math.PI / 2); pane(W, H, 0, H / 2, -hd); pane(W, H, 0, H / 2, hd);
      [-hd, hd].forEach((z) => {
        const sh = new THREE.Shape();
        sh.moveTo(-hw, 0); sh.lineTo(hw, 0); sh.lineTo(0, RH - H);
        const m = new THREE.Mesh(new THREE.ShapeGeometry(sh), glass);
        m.position.set(0, H, z); g.add(m);
      });
      ([-1, 1] as const).forEach((sd) => {
        const pane = roofPane(hw, sd), m = new THREE.Mesh(new THREE.PlaneGeometry(pane.slope, D), glass);
        m.rotation.order = pane.order; m.rotation.set(...pane.rotation); m.position.set(...pane.position); g.add(m);
      });
      bar(-0.5, 0, hd + 0.02, -0.5, 1.9, hd + 0.02, 0.06); bar(0.5, 0, hd + 0.02, 0.5, 1.9, hd + 0.02, 0.06); bar(-0.5, 1.9, hd + 0.02, 0.5, 1.9, hd + 0.02, 0.06);
      // one pot per sensor node, in the greenhouse's saved order; each stands in the automatic grid (which shrinks as
      // pots are added) until it has a saved position of its own
      const n = Math.min(h.pots.length, MAX_SCENE_POTS), k = scaleFor(n);
      h.pots.slice(0, MAX_SCENE_POTS).forEach((pot, i) => {
        const mats: LeafMats = new Map();
        const holder = new THREE.Group();
        const home = gridSlot(i, n), start = clampPos(pot.pos ?? home, k);
        holder.position.set(start[0], 0.1, start[1]);
        holder.scale.setScalar(k);
        holder.userData.pot = i;
        holder.add(mesh(new THREE.CylinderGeometry(0.55, 0.42, 0.65, 24), M("#c46849", 0.8), 0, 0.325, 0));
        const rim = mesh(new THREE.TorusGeometry(0.56, 0.07, 12, 28), M("#c46849", 0.8), 0, 0.63, 0);
        rim.rotation.x = Math.PI / 2; holder.add(rim);
        holder.add(mesh(new THREE.CylinderGeometry(0.51, 0.5, 0.1, 20), M("#3d2719", 0.95), 0, 0.58, 0));
        const plant = new THREE.Group();
        plant.position.y = 0.62; plant.rotation.y = Math.random() * 6;
        PLANTS[pot.model.shape](mats, plant, pot.model);
        holder.add(plant);
        const ring = new THREE.Mesh(new THREE.RingGeometry(0.72, 0.82, 32), goldMat);
        ring.rotation.x = -Math.PI / 2; ring.position.y = 0.02; ring.visible = false;
        holder.add(ring);
        b.pots.push({ holder, plant, mats, phase: Math.random() * 6, scale: 0.9, ring, home, k, override: null, overrideAt: 0 });
        g.add(holder);
      });
      b.ring = new THREE.Mesh(new THREE.RingGeometry(4.45, 4.7, 4, 1, Math.PI / 4), goldMat);
      b.ring.rotation.x = -Math.PI / 2; b.ring.position.y = -0.18; g.add(b.ring);
      b.lant = new THREE.Group();
      const pl = new THREE.PointLight("#ffa347", 2.4, 8, 2);
      pl.position.set(-2.2, 0.9, -2.2);
      b.lant.add(pl, mesh(new THREE.CylinderGeometry(0.1, 0.14, 0.35, 8), new THREE.MeshStandardMaterial({ color: "#543c2c", emissive: "#ffa347", emissiveIntensity: 0.8 }), -2.2, 0.25, -2.2));
      b.lant.visible = currentTod === "dusk";
      g.add(b.lant);
      // name label sprite
      const cv = document.createElement("canvas");
      cv.width = 320; cv.height = 72;
      const c = cv.getContext("2d")!;
      c.fillStyle = "rgba(255,255,255,.92)"; c.beginPath(); c.roundRect(2, 2, 316, 68, 34); c.fill();
      c.strokeStyle = "#dfe6e8"; c.stroke();
      c.fillStyle = "#1f2a2e"; c.font = '600 28px "Noto Sans Thai",system-ui,sans-serif'; c.textAlign = "center"; c.textBaseline = "middle";
      c.fillText(h.label, 160, 38, 300);
      const tex = new THREE.CanvasTexture(cv);
      tex.colorSpace = THREE.SRGBColorSpace;
      const spr = new THREE.Sprite(new THREE.SpriteMaterial({ map: tex, depthWrite: false }));
      spr.scale.set(2.4, 0.54, 1); spr.position.y = RH + 0.7; g.add(spr);
      b.disposables.push(tex, spr.material);
      return b;
    };

    let lastCount = 0;
    const rebuild = (key: string) => {
      if (key === builtKey) return;
      builtKey = key;
      drag = null;
      controls.enabled = true;
      built.forEach((b) => {
        scene.remove(b.g);
        b.g.traverse((o) => { if (o instanceof THREE.Mesh) o.geometry.dispose(); });
        b.pots.forEach((p) => p.mats.forEach((e) => e.m.dispose()));
        b.disposables.forEach((d) => d.dispose());
      });
      const hs = live.current.houses;
      const n = hs.length, cols = Math.max(1, Math.min(n, 3)), rows = Math.max(1, Math.ceil(n / cols));
      built = hs.map((h, i) => {
        const b = makeHouse(h, i);
        b.g.position.set(((i % cols) - (cols - 1) / 2) * SPACING, 0, (Math.floor(i / cols) - (rows - 1) / 2) * SPACING);
        scene.add(b.g);
        return b;
      });
      const ext = (Math.max(cols, rows) * SPACING) / 2 + 4;
      Object.assign(sun.shadow.camera, { left: -ext, right: ext, top: ext, bottom: -ext });
      sun.shadow.camera.updateProjectionMatrix();
      if (n !== lastCount) {
        const f = Math.max(1, Math.max(cols, rows) * 0.75);
        camera.position.set(7.2 * f, 5.2 * f, 8.8 * f);
        controls.target.set(0, 1, 0); controls.update();
        lastCount = n;
      }
    };
    api.current = { rebuild, setTod: applyTod };
    applyTod(currentTod);

    // Where a pot stands now: its saved place (or grid slot), or where it was just dropped until the save arrives.
    const effective = (b: Built, j: number): Pos => {
      const bp = b.pots[j];
      const base = clampPos(live.current.houses[b.index]?.pots[j]?.pos ?? bp.home, bp.k);
      if (bp.override && clock.elapsedTime - bp.overrideAt < 3 && Math.hypot(base[0] - bp.override[0], base[1] - bp.override[1]) > 0.01) return bp.override;
      return base;
    };

    // click a greenhouse to select it (ignore drags used for orbiting); while arranging, drag a pot across the floor
    const ray = new THREE.Raycaster(), ptr = new THREE.Vector2();
    const floor = new THREE.Plane(new THREE.Vector3(0, 1, 0), -0.1); // the plane pots stand on
    let down: [number, number] = [0, 0], pressed = false;
    const aim = (e: PointerEvent) => {
      const r = renderer.domElement.getBoundingClientRect();
      ptr.set(((e.clientX - r.left) / r.width) * 2 - 1, -((e.clientY - r.top) / r.height) * 2 + 1);
      ray.setFromCamera(ptr, camera);
    };
    const onFloor = (b: Built, e: PointerEvent): Pos | null => {
      aim(e);
      const pt = new THREE.Vector3();
      if (!ray.ray.intersectPlane(floor, pt)) return null;
      b.g.worldToLocal(pt);
      return [pt.x, pt.z];
    };
    const onDown = (e: PointerEvent) => {
      down = [e.clientX, e.clientY];
      pressed = true;
      const { editing: ed, current: ci } = live.current;
      const b = built[ci];
      if (!ed || !b || e.button !== 0) return;
      aim(e);
      const hit = ray.intersectObjects(b.pots.map((p) => p.holder), true)[0];
      let o: THREE.Object3D | null = hit?.object ?? null;
      while (o && o.userData.pot === undefined) o = o.parent;
      const at = onFloor(b, e);
      if (!o || !at) return;
      const i: number = o.userData.pot, p = b.pots[i].holder.position;
      drag = { b, i, off: [p.x - at[0], p.z - at[1]], from: effective(b, i), pos: [p.x, p.z], moved: false };
      controls.enabled = false; // the camera must not orbit while a pot is being carried
      renderer.domElement.setPointerCapture(e.pointerId);
    };
    const onMovePtr = (e: PointerEvent) => {
      if (!drag) return;
      const at = onFloor(drag.b, e);
      if (!at) return;
      drag.pos = clampPos([at[0] + drag.off[0], at[1] + drag.off[1]], drag.b.pots[drag.i].k);
      if (Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) drag.moved = true;
    };
    const endDrag = () => {
      const d = drag;
      drag = null;
      controls.enabled = true;
      return d;
    };
    const onUp = (e: PointerEvent) => {
      const d = endDrag();
      if (d?.moved) {
        // dropped on another pot: it goes back; otherwise save the places of every pot in this greenhouse
        const others = d.b.pots.flatMap((_, j) => (j === d.i ? [] : [effective(d.b, j)]));
        if (!overlaps(d.pos, others, d.b.pots[d.i].k)) {
          const bp = d.b.pots[d.i];
          bp.override = d.pos;
          bp.overrideAt = clock.elapsedTime;
          live.current.onMove(d.b.index, d.b.pots.map((_, j) => (j === d.i ? d.pos : effective(d.b, j))));
        }
        return;
      }
      if (!pressed || Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 5) return;
      pressed = false;
      aim(e);
      // pots first: the glass walls and roof are nearer to the camera, so they would otherwise always be hit first
      const hit = ray.intersectObjects(built.flatMap((b) => b.pots.map((p) => p.holder)), true)[0] ?? ray.intersectObjects(built.map((b) => b.g), true)[0];
      if (!hit) return;
      let o: THREE.Object3D | null = hit.object, pot = -1;
      while (o && o.userData.index === undefined) {
        if (o.userData.pot !== undefined) pot = o.userData.pot;
        o = o.parent;
      }
      if (o) live.current.onSelect(o.userData.index, pot);
    };
    // capture phase, so this runs before OrbitControls sees the press
    renderer.domElement.addEventListener("pointerdown", onDown, true);
    renderer.domElement.addEventListener("pointermove", onMovePtr);
    renderer.domElement.addEventListener("pointerup", onUp);
    renderer.domElement.addEventListener("pointercancel", endDrag);

    const resize = () => {
      const w = host.clientWidth, h = host.clientHeight;
      if (!w || !h) return;
      renderer.setSize(w, h, false); camera.aspect = w / h; camera.updateProjectionMatrix();
    };
    const ro = new ResizeObserver(resize);
    ro.observe(host);
    resize();

    const tint = new THREE.Color("#c9b037"), clock = new THREE.Clock();
    let capT = 0, raf = 0;
    const frame = () => {
      raf = requestAnimationFrame(frame);
      if (document.hidden) return;
      const dt = Math.min(clock.getDelta(), 0.1), t = clock.elapsedTime;
      const { houses: hs, current: ci, currentPot: cp, caption: cap } = live.current;
      const ch = hs[ci];
      if (ch) sun.intensity = sunBase * (currentTod === "dusk" ? 1 : 0.75 + 0.5 * Math.min(1, (ch.lux ?? 20000) / 40000));
      for (const b of built) {
        const h = hs[b.index];
        if (!h) continue;
        b.pots.forEach((bp, i) => {
          const pot = h.pots[i];
          if (!pot) return;
          const carried = drag?.b === b && drag.i === i, at = carried ? drag!.pos : effective(b, i), f = carried ? 1 : Math.min(1, dt * 12);
          bp.holder.position.x += (at[0] - bp.holder.position.x) * f;
          bp.holder.position.z += (at[1] - bp.holder.position.z) * f;
          bp.holder.position.y += ((carried ? 0.3 : 0.1) - bp.holder.position.y) * Math.min(1, dt * 14);
          bp.scale += (0.6 + 0.5 * Math.min(1, (pot.soil ?? 60) / 80) - bp.scale) * Math.min(1, dt * 2);
          bp.plant.scale.setScalar(bp.scale);
          bp.plant.rotation.z = Math.sin(t * 1.2 + bp.phase) * 0.015;
          bp.mats.forEach((e) => e.m.color.copy(e.base).lerp(tint, Math.min(1, pot.bad * 0.3)));
          bp.ring.visible = b.index === ci && i === cp;
        });
        b.ring.visible = b.index === ci;
      }
      capT += dt;
      if (capT > 0.4 && capRef.current) { capT = 0; capRef.current.textContent = cap; }
      controls.update();
      renderer.render(scene, camera);
    };
    frame();

    return () => {
      cancelAnimationFrame(raf);
      ro.disconnect();
      renderer.domElement.removeEventListener("pointerdown", onDown, true);
      renderer.domElement.removeEventListener("pointermove", onMovePtr);
      renderer.domElement.removeEventListener("pointerup", onUp);
      renderer.domElement.removeEventListener("pointercancel", endDrag);
      controls.dispose();
      built.forEach((b) => b.disposables.forEach((d) => d.dispose()));
      renderer.dispose();
      renderer.domElement.remove();
      api.current = null;
    };
  }, []);

  useEffect(() => {
    api.current?.rebuild(layoutKey);
  }, [layoutKey]);
  useEffect(() => {
    api.current?.setTod(tod);
  }, [tod]);

  return (
    <div
      ref={hostRef}
      className={cn(
        "relative h-[min(62vh,520px)] touch-none overflow-hidden rounded-xl border border-border shadow-card [&_canvas]:block [&_canvas]:h-full [&_canvas]:w-full",
        editing && "[&_canvas]:cursor-move",
      )}
    >
      <ToggleGroup
        type="single" variant="outline" size="sm" value={tod} aria-label="Time of day"
        onValueChange={(v) => v && setTod(v as Tod)} className="absolute top-3 left-3 flex-wrap bg-card"
      >
        {(["morning", "golden", "dusk"] as const).map((k) => <ToggleGroupItem key={k} value={k}>{text[k]}</ToggleGroupItem>)}
      </ToggleGroup>
      <div className="absolute top-3 right-3 flex gap-1.5">
        {editing && <Button type="button" size="sm" variant="outline" className="bg-card" onClick={() => onReset(current)}><RotateCcw />{text.reset}</Button>}
        <Button type="button" size="sm" variant={editing ? "default" : "outline"} className={cn(!editing && "bg-card")} aria-pressed={editing} onClick={() => setEditing((e) => !e)}>
          <Move />{editing ? text.done : text.edit}
        </Button>
      </div>
      <div ref={capRef} className="absolute bottom-2.5 left-3 rounded-full border border-border bg-card px-2.5 py-1 text-xs text-card-foreground empty:hidden" />
      <div className="absolute right-3 bottom-2.5 text-xs text-muted-foreground">{editing ? text.editHint : text.hint}</div>
    </div>
  );
}
