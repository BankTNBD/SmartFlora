"use client";
// Line chart of one metric over time, with the optimal range shaded. Plain SVG, no chart library.
import { Card, CardContent } from "@/components/ui/card";
import type { Range } from "@/lib/model";

const W = 480, H = 130, PAD = { l: 44, r: 8, t: 8, b: 20 };
const GAP_MS = 5 * 60_000; // no line across a hole longer than this (node was offline)
const MAX_POINTS = 600;

interface Props {
  points: { ts: Date; v: number }[];
  range?: Range; // the optimal range, shaded; none for values without one
  unit: string;
  locale: string;
  fmt: (v: number) => string;
  label: string;
  empty: string;
}

export default function HistoryChart({ points, range, unit, locale, fmt, label, empty }: Props) {
  if (points.length === 0)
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
  const vals = pts.map((p) => p.v);
  const bounds = range ?? [];
  const lo = Math.min(...vals, ...bounds), hi = Math.max(...vals, ...bounds), vspan = hi - lo || 1;
  const x = (t: number) => PAD.l + ((t - t0) / span) * (W - PAD.l - PAD.r);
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

  return (
    <Card size="sm">
      <CardContent>
        <div className="flex items-center justify-between gap-2.5">
          <span className="text-xs text-muted-foreground">{label}</span>
          <span className="text-sm text-muted-foreground">{fmt(last.v)} {unit}</span>
        </div>
        <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-label={`${label}: ${fmt(last.v)} ${unit}`} className="block h-auto w-full">
          {range && <rect x={PAD.l} y={y(range[1])} width={W - PAD.l - PAD.r} height={Math.max(0, y(range[0]) - y(range[1]))} className="fill-primary opacity-[.12]" />}
          <line x1={PAD.l} y1={H - PAD.b} x2={W - PAD.r} y2={H - PAD.b} className="stroke-border" strokeWidth="1" />
          {segments.map((s, i) => (s.includes(" ") ? <polyline key={i} points={s} className="fill-none stroke-primary" strokeWidth="2" strokeLinejoin="round" /> : <circle key={i} cx={s.split(",")[0]} cy={s.split(",")[1]} r="2" className="fill-primary" />))}
          <text x={PAD.l - 4} y={PAD.t + 8} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt(hi)}</text>
          <text x={PAD.l - 4} y={H - PAD.b} textAnchor="end" className="fill-muted-foreground text-[10px]">{fmt(lo)}</text>
          <text x={PAD.l} y={H - 5} className="fill-muted-foreground text-[10px]">{time(pts[0].ts)}</text>
          <text x={W - PAD.r} y={H - 5} textAnchor="end" className="fill-muted-foreground text-[10px]">{time(last.ts)}</text>
        </svg>
      </CardContent>
    </Card>
  );
}
