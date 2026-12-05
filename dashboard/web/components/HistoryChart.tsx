"use client";
// Line chart of one metric over time, with the optimal range shaded. Point at it (or touch it) to read a sample; the
// lowest, average and highest are written under it. Plain SVG, no chart library.
import { useState, type PointerEvent } from "react";
import { Card, CardContent } from "@/components/ui/card";
import { nearest, summarize, type Point } from "@/lib/history";
import type { Range } from "@/lib/model";

const W = 480, H = 130, PAD = { l: 44, r: 8, t: 8, b: 20 };
const GAP_MS = 5 * 60_000; // no line across a hole longer than this (node was offline)
const MAX_POINTS = 600;

interface Props {
  points: Point[];
  range?: Range; // the optimal range, shaded; none for values without one
  unit: string;
  locale: string;
  fmt: (v: number) => string;
  label: string;
  empty: string;
  t: (key: string, params?: Record<string, string | number>) => string;
}

export default function HistoryChart({ points, range, unit, locale, fmt, label, empty, t }: Props) {
  const [hover, setHover] = useState<number | null>(null); // a time, so new samples do not move the reading
  const all = summarize(points, range);
  if (!all)
    return (
      <Card size="sm">
        <CardContent>
          <div className="text-xs text-muted-foreground">{label}</div>
          <p className="text-sm text-muted-foreground">{empty}</p>
        </CardContent>
      </Card>
    );

  // Thin out long histories so the SVG stays light; keep first and last.
  const step = Math.ceil(points.length / MAX_POINTS);
  const pts = points.filter((_, i) => i % step === 0 || i === points.length - 1);
  const t0 = pts[0].ts.getTime(), t1 = pts[pts.length - 1].ts.getTime(), span = t1 - t0 || 1;
  const bounds = range ?? [];
  const lo = Math.min(all.min, ...bounds), hi = Math.max(all.max, ...bounds), vspan = hi - lo || 1;
  const x = (at: number) => PAD.l + ((at - t0) / span) * (W - PAD.l - PAD.r);
  const y = (v: number) => PAD.t + (1 - (v - lo) / vspan) * (H - PAD.t - PAD.b);

  const segments: string[] = [];
  let cur: string[] = [];
  pts.forEach((p, i) => {
    if (i && p.ts.getTime() - pts[i - 1].ts.getTime() > GAP_MS) {
      segments.push(cur.join(" "));
      cur = [];
    }
    cur.push(`${x(p.ts.getTime()).toFixed(1)},${y(p.v).toFixed(1)}`);
  });
  segments.push(cur.join(" "));
  const time = (d: Date) => d.toLocaleTimeString(locale, { hour: "2-digit", minute: "2-digit" });
  const last = pts[pts.length - 1];
  // Read from all the samples, not the thinned ones.
  const picked = hover === null ? null : points[nearest(points, Math.min(t1, Math.max(t0, hover)))];
  const reading = picked ? `${time(picked.ts)} · ${fmt(picked.v)} ${unit}` : `${fmt(last.v)} ${unit}`;
  const point = (e: PointerEvent<SVGSVGElement>) => {
    const box = e.currentTarget.getBoundingClientRect();
    const vx = ((e.clientX - box.left) / box.width) * W;
    setHover(t0 + ((vx - PAD.l) / (W - PAD.l - PAD.r)) * span);
  };

  return (
    <Card size="sm">
      <CardContent>
        <div className="flex items-center justify-between gap-2.5">
          <span className="text-xs text-muted-foreground">{label}</span>
          <span className="text-sm text-muted-foreground tabular-nums">{reading}</span>
        </div>
        <svg
          viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}: ${fmt(last.v)} ${unit}`} className="block h-auto w-full touch-pan-y"
          onPointerMove={point} onPointerDown={point} onPointerLeave={() => setHover(null)}
        >
          {range && <rect x={PAD.l} y={y(range[1])} width={W - PAD.l - PAD.r} height={Math.max(0, y(range[0]) - y(range[1]))} className="fill-primary opacity-[.12]" />}
          <line x1={PAD.l} y1={y((lo + hi) / 2)} x2={W - PAD.r} y2={y((lo + hi) / 2)} className="stroke-border" strokeWidth="1" strokeDasharray="3 3" />
          <line x1={PAD.l} y1={H - PAD.b} x2={W - PAD.r} y2={H - PAD.b} className="stroke-border" strokeWidth="1" />
          {segments.map((s, i) => (s.includes(" ") ? <polyline key={i} points={s} className="fill-none stroke-primary" strokeWidth="2" strokeLinejoin="round" /> : <circle key={i} cx={s.split(",")[0]} cy={s.split(",")[1]} r="2" className="fill-primary" />))}
          {picked && (
            <g>
              <line x1={x(picked.ts.getTime())} y1={PAD.t} x2={x(picked.ts.getTime())} y2={H - PAD.b} className="stroke-muted-foreground" strokeWidth="1" />
              <circle cx={x(picked.ts.getTime())} cy={y(picked.v)} r="3.5" className="fill-primary stroke-card" strokeWidth="1.5" />
            </g>
          )}
          <text x={PAD.l - 4} y={PAD.t + 8} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt(hi)}</text>
          <text x={PAD.l - 4} y={y((lo + hi) / 2) + 3} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt((lo + hi) / 2)}</text>
          <text x={PAD.l - 4} y={H - PAD.b} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt(lo)}</text>
          <text x={PAD.l} y={H - 5} className="fill-muted-foreground text-[10px]">{time(pts[0].ts)}</text>
          <text x={W - PAD.r} y={H - 5} textAnchor="end" className="fill-muted-foreground text-[10px]">{time(last.ts)}</text>
        </svg>
        <div className="mt-1 flex flex-wrap justify-between gap-x-3 text-xs text-muted-foreground">
          <span>{t("ch_stats", { min: fmt(all.min), avg: fmt(all.avg), max: fmt(all.max) })}</span>
          {all.inRange !== null && <span>{t("ch_in_range", { p: all.inRange })}</span>}
        </div>
      </CardContent>
    </Card>
  );
}
