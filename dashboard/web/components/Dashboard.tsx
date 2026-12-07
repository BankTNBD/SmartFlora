"use client";
import { Box, ChevronLeft, ChevronRight, ChevronDown, GripVertical, LayoutDashboard, Leaf, Sprout, X } from "lucide-react";
import dynamic from "next/dynamic";
import Link from "next/link";
import { useMemo, useState, useSyncExternalStore } from "react";
import { toast } from "sonner";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { ScrollArea } from "@/components/ui/scroll-area";
import { Sheet, SheetContent, SheetTitle } from "@/components/ui/sheet";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { Skeleton } from "@/components/ui/skeleton";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip";
import { deletePot, pairCamera, saveArchived, saveGatewayName, saveLayout, savePlant, savePositions, savePotName, saveRange } from "@/lib/actions";
import { type Greenhouse, useAlertHistory, useCameras, useGreenhouses, useHistory, usePlantTypes, usePots } from "@/lib/farm";
import { cameraOfPot, pictureAge } from "@/lib/cameras";
import { type Lang, localeOf, translate } from "@/lib/i18n";
import { MAX_SCENE_POTS, METRICS, rangeOf, type Metric } from "@/lib/model";
import { modelFor, plantName, rangesFor } from "@/lib/plants";
import { badCount, isLive, levelOf, moveBefore, moveBy, orderPots, valueOf, type Pot } from "@/lib/pots";
import { useSettings } from "@/lib/settings";
import { LOW_WATER_PCT, stationOnline } from "@/lib/station";
import { cn } from "@/lib/utils";
import AlertHistory from "./AlertHistory";
import AppHeader from "./AppHeader";
import Brand from "./Brand";
import CameraList from "./CameraList";
import ConfirmButton from "./ConfirmButton";
import HistoryChart from "./HistoryChart";
import RangeEditor from "./RangeEditor";
import Section from "./Section";
import StationPanel from "./StationPanel";
import type { SceneHouse } from "./Greenhouse3D";

// Three.js needs the browser, so the scene is loaded on the client only.
const Greenhouse3D = dynamic(() => import("./Greenhouse3D"), { ssr: false });

// Wall clock in 15 s steps, used to decide whether a pot's data is stale. 0 while rendering on the server.
const subscribeClock = (cb: () => void) => {
  const id = setInterval(cb, 5_000);
  return () => clearInterval(id);
};
const clockNow = () => Math.floor(Date.now() / 15_000) * 15_000;
const useNow = () => useSyncExternalStore(subscribeClock, clockNow, () => 0);

// Wide screens dock the pot panel beside the 3D scene; narrower ones slide it in over the page.
const WIDE = "(min-width: 1024px)";
const subscribeWide = (cb: () => void) => {
  const m = window.matchMedia(WIDE);
  m.addEventListener("change", cb);
  return () => m.removeEventListener("change", cb);
};
const useWide = () => useSyncExternalStore(subscribeWide, () => window.matchMedia(WIDE).matches, () => true);

const WINDOWS = { "1h": 3_600_000, "6h": 21_600_000, "24h": 86_400_000 } as const;
type WindowKey = keyof typeof WINDOWS;

const range = (lang: Lang, r: readonly [number, number]) => `${r[0].toLocaleString(localeOf(lang))}–${r[1].toLocaleString(localeOf(lang))}`;
const potTag = (p: Pot) => p.id.slice(-4).toUpperCase();

// Status colour + text: a pot's state is never shown by colour alone.
type Status = "ok" | "warn" | "bad" | "off";
const ALERT_VARIANT = { ok: "success", warn: "warning", bad: "destructive" } as const;
const DOT: Record<Status, string> = { ok: "bg-primary", warn: "bg-warning", bad: "bg-destructive", off: "bg-muted-foreground" };
const TEXT: Record<Status, string> = { ok: "text-primary", warn: "text-warning", bad: "text-destructive", off: "text-muted-foreground" };
const AUTO_GRID = "grid gap-3.5 grid-cols-[repeat(auto-fit,minmax(210px,1fr))]";

interface User {
  email: string;
  signOut: () => void;
}

/** `initialPotId` opens the panel of that pot right away (a link to a pot, or a test). */
export default function Dashboard({ user, initialPotId = null }: { user: User; initialPotId?: string | null }) {
  const [{ lang, curId }, update] = useSettings();
  const wide = useWide();
  const [selected, setSelected] = useState<string | null>(initialPotId); // the pot whose panel is open
  const now = useNow();
  const { greenhouses, events: ghEvents, error: ghError, offline } = useGreenhouses();
  const list: Greenhouse[] = useMemo(() => greenhouses ?? [], [greenhouses]);
  const { types } = usePlantTypes();
  const { pots: rawPots, events: potEvents, error: potsError } = usePots(list.map((g) => g.id));
  const alertHistory = useAlertHistory(list.map((g) => g.id));
  // Each pot with the ranges of its plant type, which may have been edited on the plants page.
  const pots = useMemo(
    () => Object.fromEntries(Object.entries(rawPots).map(([gw, ps]) => [gw, ps.map((p) => ({ ...p, plantRanges: rangesFor(types, p.plant) }))])),
    [rawPots, types],
  );
  const [win, setWin] = useState<WindowKey>("6h");
  const [dragId, setDragId] = useState<string | null>(null);
  const [overId, setOverId] = useState<string | null>(null);

  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);

  const gh = list.find((g) => g.id === curId) ?? list[0] ?? null;
  const ordered = (g: Greenhouse) => orderPots(pots[g.id] ?? [], g.layout).filter((p) => !p.archived);
  const ghPots = useMemo(() => (gh ? orderPots(pots[gh.id] ?? [], gh.layout).filter((p) => !p.archived) : []), [gh, pots]);
  const ghArchived = useMemo(() => (gh ? (pots[gh.id] ?? []).filter((p) => p.archived).sort((a, b) => a.id.localeCompare(b.id)) : []), [gh, pots]);
  const pot = ghPots.find((p) => p.id === selected) ?? null;
  const cameras = useCameras(gh?.id ?? null);
  const image = pot ? (cameraOfPot(cameras, pot.id)?.image ?? null) : null;
  const { samples, error: histError } = useHistory(gh?.id ?? null, pot?.id ?? null, WINDOWS[win], now);

  const events = useMemo(
    () => [...potEvents, ...ghEvents].sort((a, b) => b.ts.getTime() - a.ts.getTime()).slice(0, 30),
    [potEvents, ghEvents],
  );
  const error = ghError ?? potsError;
  const denied = error?.denied ?? false;

  const ghName = (g: Greenhouse) => g.name ?? `${t("house")} ${g.suffix}`;
  const potName = (p: Pot) => p.name ?? `${t("pot")} ${potTag(p)}`;
  const spName = (p: Pot) => plantName(types, p.plant, lang, (id) => t("sp_" + id));
  const fmt = (m: Metric, v: number) => (m.k === "lux" ? Math.round(v).toLocaleString(loc) : v.toFixed(1));
  // A failed save is a toast in the corner: the field that failed may be off screen.
  const run = (p: Promise<unknown>) => void p.catch((e: Error) => toast.error(t("save_error", { e: e.message })));

  const allPots = list.flatMap((g) => ordered(g).map((p) => ({ g, p })));
  // Tank problems come first: they can stop the watering of every pot in the greenhouse.
  const tankAlerts = list.flatMap((g) => {
    const tank = g.tank;
    if (!tank || !stationOnline(tank, g.control, now)) return [];
    const low = tank.level !== null && tank.level < LOW_WATER_PCT
      ? [{ status: "warn" as const, key: g.id + "water", body: <><b>{ghName(g)}</b> · {t("st_low_water")} ({tank.level.toFixed(0)} %)</> }]
      : [];
    return [...low, ...tank.faults.map((f) => ({ status: "bad" as const, key: g.id + f.sensor, body: <><b>{ghName(g)}</b> · {t("sensor_" + f.sensor)}: {t("code_" + f.code)}</> }))];
  });
  const potAlerts = allPots.flatMap(({ g, p }) => {
    const who = <><b>{ghName(g)}</b> · {potName(p)}</>;
    if (!isLive(p, now)) return [{ status: "warn" as const, key: g.id + p.id, body: <>{who} · {t("al_offline")}</> }];
    return METRICS.flatMap((m) => {
      const v = valueOf(p, m, now), l = levelOf(p, m, now);
      if (v === null || l === null || l === "ok") return [];
      return [{
        status: l === "low" ? ("warn" as const) : ("bad" as const), key: g.id + p.id + m.k,
        body: <>{who} · {t("m_" + m.k)} {t("al_" + l)} ({fmt(m, v)} {m.unit}, {t("al_range")} {range(lang, rangeOf(p, m.k))} {m.unit})</>,
      }];
    });
  });
  const alerts = [...tankAlerts, ...potAlerts];
  const soils = allPots.map(({ p }) => valueOf(p, METRICS[0], now)).filter((v): v is number => v !== null);
  const avgSoil = soils.length ? (soils.reduce((a, b) => a + b, 0) / soils.length).toFixed(0) : "—";

  const scene: SceneHouse[] = list.map((g) => {
    const ps = ordered(g);
    const lux = ps.map((p) => valueOf(p, METRICS[3], now)).filter((v): v is number => v !== null);
    return {
      label: ghName(g),
      lux: lux.length ? Math.max(...lux) : null,
      pots: ps.map((p) => ({ model: modelFor(types, p.plant), soil: valueOf(p, METRICS[0], now), bad: badCount(p, now), pos: g.positions[p.id] ?? null })),
    };
  });
  const curIdx = Math.max(0, list.findIndex((g) => g.id === gh?.id));
  const curPotIdx = ghPots.findIndex((p) => p.id === pot?.id);
  const caption = gh && pot
    ? (() => {
        const b = badCount(pot, now), soil = valueOf(pot, METRICS[0], now);
        return `${ghName(gh)} · ${potName(pot)} · ${spName(pot)} · ${t("cap_soil")} ${soil === null ? "—" : soil.toFixed(0) + "%"} · ${isLive(pot, now) ? (b ? t("health_n", { n: b }) : t("health_ok")) : t("offline")}`;
      })()
    : gh ? ghName(gh) : "";

  const series = useMemo(
    () => Object.fromEntries(METRICS.map((m) => [m.k, samples.flatMap((s) => (typeof s.readings[m.field] === "number" ? [{ ts: s.ts, v: s.readings[m.field] as number }] : []))])),
    [samples],
  );

  const exportCsv = () => {
    if (!gh || !pot) return;
    const rows = [[t("csv_time"), ...METRICS.map((m) => `${t("m_" + m.k)} (${m.unit})`)].join(",")];
    for (const s of samples) rows.push([s.ts.toISOString(), ...METRICS.map((m) => s.readings[m.field] ?? "")].join(","));
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob(["﻿" + rows.join("\n")], { type: "text/csv;charset=utf-8" }));
    a.download = `smartflora-${gh.suffix}-${potTag(pot)}.csv`;
    a.click();
    setTimeout(() => URL.revokeObjectURL(a.href), 1000);
  };

  const select = (gid: string, nid: string | null) => {
    update({ curId: gid });
    setSelected(nid);
  };
  const reorder = (next: string[]) => {
    if (gh && next !== order) run(saveLayout(gh.id, next));
  };
  const order = ghPots.map((p) => p.id);

  if (denied)
    return (
      <main className="mx-auto max-w-[520px] px-4 pt-20">
        <Brand className="mb-4" />
        <Card>
          <CardHeader><CardTitle className="text-xl">{t("no_access_title")}</CardTitle></CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm text-muted-foreground">{t("no_access_desc", { email: user.email })}</p>
            <Button variant="outline" onClick={user.signOut}>{t("sign_out")}</Button>
          </CardContent>
        </Card>
      </main>
    );

  const healthOf = (p: Pot): Status => (!isLive(p, now) ? "off" : badCount(p, now) === 0 ? "ok" : badCount(p, now) > 1 ? "bad" : "warn");
  const healthText = (p: Pot) => (!isLive(p, now) ? t("offline") : badCount(p, now) === 0 ? t("health_ok") : t("health_n", { n: badCount(p, now) }));
  const plantOptions = [...(types.some((x) => x.id === pot?.plant) || !pot ? [] : [{ id: pot.plant, label: spName(pot) }]), ...types.map((x) => ({ id: x.id, label: plantName(types, x.id, lang, (id) => t("sp_" + id)) }))];

  // Only an offline pot can be deleted: one that is still sending would be back within seconds.
  const deleteButton = (p: Pot) =>
    gh && !isLive(p, now) ? (
      <ConfirmButton
        title={t("del_title", { n: potName(p) })} description={t("del_confirm")} confirm={t("del")} cancel={t("pt_cancel")}
        onConfirm={() => run(deletePot(gh.id, p.id, cameras.filter((c) => c.nodeId === p.id).map((c) => c.id)))}
      >
        {t("del")}
      </ConfirmButton>
    ) : null;

  // Everything about the selected pot: name, plant, status, camera, readings with their ranges, and history.
  const panel = gh && pot ? (
    <div className="space-y-4">
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <h3 className="truncate text-[1.15rem] font-bold">{potName(pot)}</h3>
          <div className="text-sm text-muted-foreground">{spName(pot)}</div>
        </div>
        {wide && <Button type="button" variant="ghost" size="icon-sm" aria-label={t("dismiss")} onClick={() => setSelected(null)}><X /></Button>}
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <Badge variant={isLive(pot, now) ? "ok" : "off"}>{isLive(pot, now) ? t("live") : t("offline")}</Badge>
        <Badge variant={healthOf(pot)}>{!isLive(pot, now) ? t("never") : healthText(pot)}</Badge>
        <span className="text-sm text-muted-foreground">{t("updated")}: {pot.ts ? pot.ts.toLocaleTimeString(loc) : "—"}</span>
      </div>

      <div className="grid gap-3 sm:grid-cols-2">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="pot-name">{t("pot_name")}</Label>
          <Input
            id="pot-name" key={pot.id + (pot.name ?? "")} defaultValue={pot.name ?? ""} placeholder={`${t("pot")} ${potTag(pot)}`} maxLength={24}
            onBlur={(e) => { if (e.target.value.trim() !== (pot.name ?? "")) run(savePotName(gh.id, pot.id, e.target.value)); }}
            onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
          />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="pot-crop">{t("crop")}</Label>
          <Select value={pot.plant} onValueChange={(v) => run(savePlant(gh.id, pot.id, v))}>
            <SelectTrigger id="pot-crop" className="w-full"><SelectValue /></SelectTrigger>
            <SelectContent>
              {plantOptions.map((o) => <SelectItem key={o.id} value={o.id}>{o.label}</SelectItem>)}
            </SelectContent>
          </Select>
        </div>
      </div>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <Link className="text-sm text-muted-foreground hover:text-primary" href="/plants">{t("pt_manage")}</Link>
        <div className="flex gap-2">
          <Button type="button" variant="outline" size="sm" title={t("archive_hint")} onClick={() => run(saveArchived(gh.id, pot.id, true))}>{t("archive")}</Button>
          {deleteButton(pot)}
        </div>
      </div>

      <Card size="sm">
        <CardHeader><CardTitle className="text-xs font-normal text-muted-foreground">{t("cam_title")}</CardTitle></CardHeader>
        <CardContent>
          {image ? (
            <>
              {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL from Firestore, nothing to optimise */}
              <img src={image.src} alt={t("cam_title")} className="block h-auto w-full rounded-lg bg-black/5" />
              <div className="mt-2 text-sm text-muted-foreground">{pictureAge(t, now, image.ts)}</div>
            </>
          ) : (
            <div className="text-sm text-muted-foreground">{t("cam_none")}</div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-3 sm:grid-cols-2">
        {METRICS.map((m) => {
          const v = valueOf(pot, m, now), l = levelOf(pot, m, now), r = rangeOf(pot, m.k);
          return (
            <Card key={m.k} size="sm">
              <CardContent>
                <div className="text-xs text-muted-foreground">{t("m_" + m.k)}</div>
                <div className="my-0.5 text-[1.75rem] leading-tight font-bold">{v === null ? "—" : fmt(m, v)}<small className="text-sm font-normal text-muted-foreground"> {m.unit}</small></div>
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                  <Badge variant={l === "ok" ? "ok" : l === null ? "off" : "warn"}>{t(l === null ? "st_none" : "st_" + l)}</Badge>
                  <span className="text-xs text-muted-foreground">{t("optimal")} {range(lang, r)} {m.unit}</span>
                </div>
                <RangeEditor
                  key={pot.id + m.k + r.join("-")} metric={m} range={r} custom={!!pot.ranges[m.k]} t={t} locale={loc}
                  onSave={(next) => run(saveRange(gh.id, pot.id, m.k, next))}
                />
              </CardContent>
            </Card>
          );
        })}
      </div>

      <div>
        <h3 className="mb-2 text-[1.05rem] font-bold">{t("hist_title")}</h3>
        <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
          <ToggleGroup type="single" variant="outline" size="sm" value={win} onValueChange={(v) => v && setWin(v as WindowKey)} aria-label={t("hist_title")}>
            {(Object.keys(WINDOWS) as WindowKey[]).map((k) => <ToggleGroupItem key={k} value={k}>{t("hist_" + k)}</ToggleGroupItem>)}
          </ToggleGroup>
          <Button variant="outline" size="sm" onClick={exportCsv} disabled={samples.length === 0}>{t("export")}</Button>
        </div>
        <p className="mb-3 text-sm text-muted-foreground">{t("hist_points", { n: samples.length })}</p>
        {histError && !histError.denied && <Alert variant="destructive" className="mb-3">{t("conn_error", { e: histError.message })}</Alert>}
        <div className="grid gap-3">
          {METRICS.map((m) => (
            <HistoryChart
              key={m.k} points={series[m.k]} range={rangeOf(pot, m.k)} unit={m.unit} locale={loc}
              fmt={(v) => fmt(m, v)} label={t("m_" + m.k)} empty={t("hist_none")} t={t}
            />
          ))}
        </div>
      </div>
    </div>
  ) : null;

  return (
    <>
      <AppHeader
        user={user}
        links={[
          { href: "#overview", label: t("nav_overview"), icon: LayoutDashboard },
          { href: "#farm3d", label: t("nav_3d"), icon: Box },
          { href: "#detail", label: t("nav_detail"), icon: Sprout },
          { href: "/plants", label: t("nav_plants"), icon: Leaf },
        ]}
      />

      <main className="mx-auto max-w-[1280px] px-4 pb-16">
        <div className="pt-11 pb-5">
          <h1 className="text-[clamp(2rem,6vw,3.2rem)] leading-[1.1] font-bold">{t("hero_title")}</h1>
          <p className="mt-2 max-w-[60ch] text-[1.05rem] text-muted-foreground">{t("hero_desc")}</p>
        </div>

        <div className="space-y-2">
          {error && !denied && <Alert variant="destructive">{t("conn_error", { e: error.message })}</Alert>}
          {offline && !error && <Alert variant="warning" role="status">{t("offline_cache")}</Alert>}
        </div>
        {greenhouses === null && !error && (
          <div className={cn(AUTO_GRID, "mt-4")} role="status" aria-label={t("loading")}>
            {[0, 1, 2, 3].map((i) => <Skeleton key={i} className="h-24 rounded-xl" />)}
          </div>
        )}
        {greenhouses !== null && list.length === 0 && <p className="text-sm text-muted-foreground">{t("empty")}</p>}

        <Section id="overview" title={t("ov_title")}>
          <div className={AUTO_GRID}>
            {([
              [t("k_houses"), list.length, "off"],
              [t("k_pots"), allPots.length, "off"],
              [t("k_alerts"), alerts.length, alerts.length ? "warn" : "ok"],
              [t("k_soil"), <>{avgSoil}<small className="text-sm font-normal text-muted-foreground"> %</small></>, "off"],
            ] as [string, React.ReactNode, Status][]).map(([label, v, status], i) => (
              <Card key={i} size="sm">
                <CardContent>
                  <div className="text-xs text-muted-foreground">{label}</div>
                  <div className={cn("text-[2rem] leading-tight font-bold", status !== "off" && TEXT[status])}>{v}</div>
                </CardContent>
              </Card>
            ))}
          </div>
          <Card className="mt-3.5">
            <CardHeader><CardTitle>{t("alerts_title")}</CardTitle></CardHeader>
            <CardContent>
              <div className="grid max-h-72 gap-1.5 overflow-y-auto pr-1" role="list" aria-live="polite">
                {alerts.length
                  ? alerts.map((a) => <Alert key={a.key} role="listitem" variant={ALERT_VARIANT[a.status]}><div>{a.body}</div></Alert>)
                  : <Alert role="listitem" variant="success">{t("alerts_none")}</Alert>}
              </div>
            </CardContent>
          </Card>
          <AlertHistory
            alerts={alertHistory.alerts} error={alertHistory.error} lang={lang}
            house={(gid) => { const g = list.find((x) => x.id === gid); return g ? ghName(g) : gid; }}
            pot={(gid, nid) => { const p = (pots[gid] ?? []).find((x) => x.id === nid); return p ? potName(p) : `${t("pot")} ${nid.slice(-4).toUpperCase()}`; }}
          />
        </Section>

        <Section id="farm3d" title={t("d3_title")}>
        <ToggleGroup type="single" variant="outline" className="mb-3 flex-wrap" value={gh?.id ?? ""} onValueChange={(v) => v && select(v, null)} aria-label={t("house")}>
          {list.map((g) => {
            const ps = ordered(g), live = ps.filter((p) => isLive(p, now)), bad = ps.reduce((n, p) => n + badCount(p, now), 0);
            const status: Status = live.length === 0 ? "off" : bad === 0 ? "ok" : bad > 1 ? "bad" : "warn";
            return (
              <ToggleGroupItem key={g.id} value={g.id}>
                <span aria-hidden="true" className={cn("size-2 rounded-full", DOT[status])} />{ghName(g)} · {ps.length} {t("pot")}
              </ToggleGroupItem>
            );
          })}
        </ToggleGroup>

          {gh && (
          <div className="mb-3.5 flex max-w-xs flex-col gap-1.5">
            <Label htmlFor="gh-name">{t("gh_name")}</Label>
            <Input
              id="gh-name" key={gh.id + (gh.name ?? "")} defaultValue={gh.name ?? ""} placeholder={`${t("house")} ${gh.suffix}`} maxLength={24}
              onBlur={(e) => { if (e.target.value.trim() !== (gh.name ?? "")) run(saveGatewayName(gh.id, e.target.value)); }}
              onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
            />
          </div>
          )}

          {gh && <StationPanel key={gh.id} gh={gh} lang={lang} now={now} />}

          <div className="grid items-start gap-5 lg:grid-cols-[minmax(0,1fr)_400px]">
            <div className="min-w-0 space-y-6">
              <div>
                <Greenhouse3D
                  houses={scene} current={curIdx} currentPot={curPotIdx} caption={caption}
                  onSelect={(gi, pi) => {
                    const g = list[gi];
                    if (!g) return;
                    select(g.id, pi >= 0 ? (ordered(g)[pi]?.id ?? null) : null);
                  }}
                  onMove={(gi, positions) => {
                    const g = list[gi];
                    if (!g) return;
                    // every pot keeps the place it has now, so moving one never makes another jump
                    run(savePositions(g.id, Object.fromEntries(ordered(g).slice(0, MAX_SCENE_POTS).map((p, i) => [p.id, positions[i]]))));
                  }}
                  onReset={(gi) => { const g = list[gi]; if (g) run(savePositions(g.id, null)); }}
                  text={{ morning: t("tod_morning"), golden: t("tod_golden"), dusk: t("tod_dusk"), hint: t("d3_hint"), edit: t("l3_edit"), done: t("l3_done"), reset: t("l3_reset"), editHint: t("l3_edit_hint") }}
                />
                {list.some((g) => ordered(g).length > MAX_SCENE_POTS) && <p className="mt-2 text-sm text-muted-foreground">{t("d3_limit", { n: MAX_SCENE_POTS })}</p>}
              </div>
              {gh && (
                <div id="detail">
              <h3 className="mb-1 text-[1.05rem] font-bold">{t("pots_title")}</h3>
              <p className="mb-3 text-sm text-muted-foreground">{t("pots_hint")}</p>
              {ghPots.length === 0 && <p className="text-sm text-muted-foreground">{t("no_pots")}</p>}
              <div className="grid gap-3.5 grid-cols-[repeat(auto-fill,minmax(180px,1fr))]">
                {ghPots.map((p, i) => (
                  <Card
                    key={p.id} size="sm"
                    className={cn(
                      "relative cursor-pointer motion-safe:transition-transform motion-safe:hover:-translate-y-0.5",
                      p.id === pot?.id && "border-primary ring-2 ring-primary",
                      dragId === p.id && "opacity-45",
                      overId === p.id && dragId !== p.id && "outline-2 outline-offset-2 outline-warning outline-dashed",
                    )}
                    draggable
                    onDragStart={(e) => { setDragId(p.id); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", p.id); }}
                    onDragOver={(e) => { if (dragId) { e.preventDefault(); setOverId(p.id); } }}
                    onDragLeave={() => setOverId((o) => (o === p.id ? null : o))}
                    onDrop={(e) => { e.preventDefault(); if (dragId) reorder(moveBefore(order, dragId, p.id)); setDragId(null); setOverId(null); }}
                    onDragEnd={() => { setDragId(null); setOverId(null); }}
                  >
                    <CardContent className="space-y-2">
                      <Button
                        type="button" variant="ghost" aria-pressed={p.id === pot?.id} onClick={() => select(gh.id, p.id)}
                        className="block h-auto w-full rounded-none p-0 text-left font-normal whitespace-normal hover:bg-transparent"
                      >
                        <div className="font-semibold">{potName(p)}</div>
                        <div className="text-sm text-muted-foreground">{spName(p)}</div>
                        <div className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1">
                          <Badge variant={healthOf(p)}>{healthText(p)}</Badge>
                          <span className="text-sm text-muted-foreground">{t("m_soil")} {valueOf(p, METRICS[0], now) === null ? "—" : `${fmt(METRICS[0], valueOf(p, METRICS[0], now)!)} %`}</span>
                        </div>
                      </Button>
                      <div className="flex items-center gap-1">
                        <Tooltip>
                          <TooltipTrigger asChild>
                            <span role="img" aria-label={t("drag")} className="cursor-grab text-muted-foreground"><GripVertical className="size-4" /></span>
                          </TooltipTrigger>
                          <TooltipContent>{t("drag")}</TooltipContent>
                        </Tooltip>
                        <Button type="button" variant="outline" size="icon-xs" aria-label={t("move_left")} disabled={i === 0} onClick={() => reorder(moveBy(order, p.id, -1))}><ChevronLeft /></Button>
                        <Button type="button" variant="outline" size="icon-xs" aria-label={t("move_right")} disabled={i === ghPots.length - 1} onClick={() => reorder(moveBy(order, p.id, 1))}><ChevronRight /></Button>
                      </div>
                    </CardContent>
                  </Card>
                ))}
              </div>
              {ghArchived.length > 0 && (
                <Collapsible className="mt-3.5 group/archived">
                  <CollapsibleTrigger asChild>
                    <Button variant="ghost" size="sm" className="text-muted-foreground">
                      <ChevronDown className="transition-transform group-data-[state=closed]/archived:-rotate-90" />
                      {t("archived_title", { n: ghArchived.length })}
                    </Button>
                  </CollapsibleTrigger>
                  <CollapsibleContent className="mt-1 space-y-1.5">
                    {ghArchived.map((p) => (
                      <div key={p.id} className="flex flex-wrap items-center justify-between gap-2.5 text-sm">
                        <span>{potName(p)} · {spName(p)}</span>
                        <div className="flex gap-2">
                          <Button type="button" variant="outline" size="sm" onClick={() => run(saveArchived(gh.id, p.id, false))}>{t("unarchive")}</Button>
                          {deleteButton(p)}
                        </div>
                      </div>
                    ))}
                  </CollapsibleContent>
                </Collapsible>
              )}
              <CameraList
                cameras={cameras} pots={pots[gh.id] ?? []} now={now} potName={potName} t={t}
                onPair={(id, nodeId, others) => run(pairCamera(gh.id, id, nodeId, others))}
              />
                </div>
              )}
            </div>
            {wide && (
              <aside aria-label={t("detail_title")} className="sticky top-[76px] max-h-[calc(100vh-92px)] overflow-y-auto rounded-xl">
                <Card>
                  <CardContent>
                    {panel ?? <p className="text-sm text-muted-foreground">{t("panel_empty")}</p>}
                  </CardContent>
                </Card>
              </aside>
            )}
          </div>
          {!wide && (
            <Sheet open={panel !== null} onOpenChange={(o) => !o && setSelected(null)}>
              <SheetContent side="right" onOpenAutoFocus={(e) => e.preventDefault()} className="gap-0 overflow-y-auto p-4 data-[side=right]:w-full data-[side=right]:sm:max-w-md">
                <SheetTitle className="sr-only">{pot ? potName(pot) : t("detail_title")}</SheetTitle>
                {panel}
              </SheetContent>
            </Sheet>
          )}
        </Section>

        <Section title={t("log_title")}>
          <Card>
            <CardContent>
              <ScrollArea className="h-36 font-mono text-xs text-muted-foreground">
                {events.map((e, i) => (
                  <div key={i}>
                    {e.ts.toLocaleTimeString(loc)}{" "}
                    {e.kind === "connected"
                      ? t("l_online", { n: e.n })
                      : (() => {
                          const g = list.find((x) => x.id === e.gateway), p = (pots[e.gateway] ?? []).find((x) => x.id === e.node);
                          return t("l_node", { h: g ? ghName(g) : e.gateway, p: p ? potName(p) : e.node.slice(-4), s: t(e.state === "online" ? "live" : "offline") });
                        })()}
                  </div>
                ))}
              </ScrollArea>
            </CardContent>
          </Card>
        </Section>
      </main>
      <footer className="px-4 pt-6 pb-10 text-center text-xs text-muted-foreground">{t("foot")}</footer>
    </>
  );
}
