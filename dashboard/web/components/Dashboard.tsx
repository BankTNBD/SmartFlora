"use client";
import dynamic from "next/dynamic";
import { useMemo, useState, useSyncExternalStore } from "react";
import { saveGatewayName, saveLayout, savePlant, savePotName, saveRange } from "@/lib/actions";
import { type Greenhouse, useCamera, useGreenhouses, useHistory, usePots } from "@/lib/farm";
import { type Lang, localeOf, translate } from "@/lib/i18n";
import { METRICS, rangeOf, SPECIES_LIST, toSpecies, type Metric } from "@/lib/model";
import { badCount, isLive, levelOf, moveBefore, moveBy, orderPots, valueOf, type Pot } from "@/lib/pots";
import { useSettings } from "@/lib/settings";
import HistoryChart from "./HistoryChart";
import RangeEditor from "./RangeEditor";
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

const WINDOWS = { "1h": 3_600_000, "6h": 21_600_000, "24h": 86_400_000 } as const;
type WindowKey = keyof typeof WINDOWS;

const range = (lang: Lang, r: readonly [number, number]) => `${r[0].toLocaleString(localeOf(lang))}–${r[1].toLocaleString(localeOf(lang))}`;
const potTag = (p: Pot) => p.id.slice(-4).toUpperCase();

interface User {
  email: string;
  signOut: () => void;
}

export default function Dashboard({ user }: { user: User }) {
  const [{ lang, curId, curNode }, update] = useSettings();
  const now = useNow();
  const { greenhouses, events: ghEvents, error: ghError } = useGreenhouses();
  const list: Greenhouse[] = useMemo(() => greenhouses ?? [], [greenhouses]);
  const { pots, events: potEvents, error: potsError } = usePots(list.map((g) => g.id));
  const [win, setWin] = useState<WindowKey>("6h");
  const [saveError, setSaveError] = useState<string | null>(null);
  const [dragId, setDragId] = useState<string | null>(null);
  const [overId, setOverId] = useState<string | null>(null);

  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);

  const gh = list.find((g) => g.id === curId) ?? list[0] ?? null;
  const ordered = (g: Greenhouse) => orderPots(pots[g.id] ?? [], g.layout);
  const ghPots = useMemo(() => (gh ? orderPots(pots[gh.id] ?? [], gh.layout) : []), [gh, pots]);
  const pot = ghPots.find((p) => p.id === curNode) ?? ghPots[0] ?? null;
  const image = useCamera(gh?.id ?? null, pot?.id ?? null);
  const { samples, error: histError } = useHistory(gh?.id ?? null, pot?.id ?? null, WINDOWS[win]);

  const events = useMemo(
    () => [...potEvents, ...ghEvents].sort((a, b) => b.ts.getTime() - a.ts.getTime()).slice(0, 30),
    [potEvents, ghEvents],
  );
  const error = ghError ?? potsError;
  const denied = error?.denied ?? false;

  const ghName = (g: Greenhouse) => g.name ?? `${t("house")} ${g.suffix}`;
  const potName = (p: Pot) => p.name ?? `${t("pot")} ${potTag(p)}`;
  const spName = (p: Pot) => t("sp_" + p.plant);
  const fmt = (m: Metric, v: number) => (m.k === "lux" ? Math.round(v).toLocaleString(loc) : v.toFixed(1));
  const run = (p: Promise<unknown>) => void p.then(() => setSaveError(null), (e: Error) => setSaveError(e.message));

  const allPots = list.flatMap((g) => ordered(g).map((p) => ({ g, p })));
  const alerts = allPots.flatMap(({ g, p }) => {
    const who = <><b>{ghName(g)}</b> · {potName(p)}</>;
    if (!isLive(p, now)) return [{ cls: "warn", key: g.id + p.id, body: <>{who} · {t("al_offline")}</> }];
    return METRICS.flatMap((m) => {
      const v = valueOf(p, m, now), l = levelOf(p, m, now);
      if (v === null || l === null || l === "ok") return [];
      return [{
        cls: l === "low" ? "warn" : "bad", key: g.id + p.id + m.k,
        body: <>{who} · {t("m_" + m.k)} {t("al_" + l)} ({fmt(m, v)} {m.unit}, {t("al_range")} {range(lang, rangeOf(p.plant, p.ranges, m.k))} {m.unit})</>,
      }];
    });
  });
  const soils = allPots.map(({ p }) => valueOf(p, METRICS[0], now)).filter((v): v is number => v !== null);
  const avgSoil = soils.length ? (soils.reduce((a, b) => a + b, 0) / soils.length).toFixed(0) : "—";

  const scene: SceneHouse[] = list.map((g) => {
    const ps = ordered(g);
    const lux = ps.map((p) => valueOf(p, METRICS[3], now)).filter((v): v is number => v !== null);
    return {
      label: ghName(g),
      lux: lux.length ? Math.max(...lux) : null,
      pots: ps.map((p) => ({ species: p.plant, soil: valueOf(p, METRICS[0], now), bad: badCount(p, now) })),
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

  const select = (gid: string, nid: string | null) => update({ curId: gid, curNode: nid });
  const reorder = (next: string[]) => {
    if (gh && next !== order) run(saveLayout(gh.id, next));
  };
  const order = ghPots.map((p) => p.id);

  if (denied)
    return (
      <main className="wrap" style={{ paddingTop: 80, maxWidth: 520 }}>
        <div className="brand" style={{ marginBottom: 16 }}>🌱 SmartFlora</div>
        <div className="card">
          <h1 style={{ fontSize: "1.3rem" }}>{t("no_access_title")}</h1>
          <p className="meta">{t("no_access_desc", { email: user.email })}</p>
          <button className="btn" onClick={user.signOut}>{t("sign_out")}</button>
        </div>
      </main>
    );

  const liveCls = (p: Pot) => (isLive(p, now) ? "ok" : "off");
  const healthCls = (p: Pot) => (!isLive(p, now) ? "off" : badCount(p, now) === 0 ? "ok" : badCount(p, now) > 1 ? "bad" : "warn");

  return (
    <>
      <header className="top"><div className="bar">
        <div className="brand">🌱 SmartFlora</div>
        <nav className="nav" aria-label="Sections">
          <a href="#overview">{t("nav_overview")}</a>
          <a href="#farm3d">{t("nav_3d")}</a>
          <a href="#detail">{t("nav_detail")}</a>
        </nav>
        <div className="switch" role="group" aria-label="Language">
          {(["th", "en"] as const).map((l) => (
            <button key={l} className="chip" aria-pressed={lang === l} onClick={() => update({ lang: l })}>{l === "th" ? "ไทย" : "EN"}</button>
          ))}
        </div>
        <div className="switch">
          <span>{user.email}</span>
          <button className="chip" onClick={user.signOut}>{t("sign_out")}</button>
        </div>
      </div></header>

      <main className="wrap">
        <div className="hero"><h1>{t("hero_title")}</h1><p>{t("hero_desc")}</p></div>

        {error && !denied && <div className="alert bad" role="alert">{t("conn_error", { e: error.message })}</div>}
        {saveError && <div className="alert bad" role="alert">{t("save_error", { e: saveError })}</div>}
        {greenhouses === null && !error && <p className="meta">{t("loading")}</p>}
        {greenhouses !== null && list.length === 0 && <p className="meta">{t("empty")}</p>}

        <section id="overview">
          <h2>{t("ov_title")}</h2>
          <div className="grid">
            {[
              [t("k_houses"), list.length, ""],
              [t("k_pots"), allPots.length, ""],
              [t("k_alerts"), alerts.length, alerts.length ? "warn" : "ok"],
              [t("k_soil"), <>{avgSoil}<small> %</small></>, ""],
            ].map(([label, v, cls], i) => (
              <div className="card tile" key={i}><div className="label">{label}</div><div className={`val ${cls}`}>{v}</div></div>
            ))}
          </div>
          <div className="card" style={{ marginTop: 14 }}>
            <b>{t("alerts_title")}</b>
            <div className="alerts" aria-live="polite">
              {alerts.length ? alerts.map((a) => <div key={a.key} className={`alert ${a.cls}`}>{a.body}</div>) : <div className="alert ok">{t("alerts_none")}</div>}
            </div>
          </div>
        </section>

        <section id="farm3d">
          <h2>{t("d3_title")}</h2>
          <Greenhouse3D
            houses={scene} current={curIdx} currentPot={curPotIdx} caption={caption}
            onSelect={(gi, pi) => {
              const g = list[gi];
              if (!g) return;
              select(g.id, pi >= 0 ? (ordered(g)[pi]?.id ?? null) : null);
            }}
            text={{ morning: t("tod_morning"), golden: t("tod_golden"), dusk: t("tod_dusk"), hint: t("d3_hint") }}
          />
        </section>

        <section id="detail">
          <h2>{t("detail_title")}</h2>
          <div className="row" style={{ marginBottom: 12 }}>
            <div className="switch" role="group" aria-label={t("house")}>
              {list.map((g) => {
                const ps = ordered(g), live = ps.filter((p) => isLive(p, now)), bad = ps.reduce((n, p) => n + badCount(p, now), 0);
                return (
                  <button key={g.id} className="chip" aria-pressed={g.id === gh?.id} onClick={() => select(g.id, null)}>
                    <span className={`hd ${live.length === 0 ? "off" : bad === 0 ? "" : bad > 1 ? "bad" : "warn"}`} />{ghName(g)} · {ps.length} {t("pot")}
                  </button>
                );
              })}
            </div>
          </div>

          {gh && (
            <>
              <div className="row" style={{ marginBottom: 14 }}>
                <label>
                  <span>{t("gh_name")} </span>
                  <input
                    key={gh.id + (gh.name ?? "")} defaultValue={gh.name ?? ""} placeholder={`${t("house")} ${gh.suffix}`} maxLength={24}
                    onBlur={(e) => { if (e.target.value.trim() !== (gh.name ?? "")) run(saveGatewayName(gh.id, e.target.value)); }}
                    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                  />
                </label>
              </div>

              <h3 style={{ fontSize: "1.05rem", marginBottom: 4 }}>{t("pots_title")}</h3>
              <p className="meta" style={{ marginTop: 0 }}>{t("pots_hint")}</p>
              {ghPots.length === 0 && <p className="meta">{t("no_pots")}</p>}
              <div className="pots">
                {ghPots.map((p, i) => (
                  <div
                    key={p.id}
                    className={`card potcard${p.id === pot?.id ? " sel" : ""}${dragId === p.id ? " dragging" : ""}${overId === p.id && dragId !== p.id ? " over" : ""}`}
                    draggable
                    onDragStart={(e) => { setDragId(p.id); e.dataTransfer.effectAllowed = "move"; e.dataTransfer.setData("text/plain", p.id); }}
                    onDragOver={(e) => { if (dragId) { e.preventDefault(); setOverId(p.id); } }}
                    onDragLeave={() => setOverId((o) => (o === p.id ? null : o))}
                    onDrop={(e) => { e.preventDefault(); if (dragId) reorder(moveBefore(order, dragId, p.id)); setDragId(null); setOverId(null); }}
                    onDragEnd={() => { setDragId(null); setOverId(null); }}
                  >
                    <button type="button" className="potbtn" aria-pressed={p.id === pot?.id} onClick={() => select(gh.id, p.id)}>
                      <div className="name">{potName(p)}</div>
                      <div className="meta">{spName(p)}</div>
                      <div style={{ marginTop: 6 }}>
                        <span className={`status ${healthCls(p)}`}>
                          {!isLive(p, now) ? t("offline") : badCount(p, now) === 0 ? t("health_ok") : t("health_n", { n: badCount(p, now) })}
                        </span>{" "}
                        <span className="meta">{t("m_soil")} {valueOf(p, METRICS[0], now) === null ? "—" : `${fmt(METRICS[0], valueOf(p, METRICS[0], now)!)} %`}</span>
                      </div>
                    </button>
                    <div className="tools">
                      <span className="grip" title={t("drag")} aria-hidden="true">⠿</span>
                      <button type="button" aria-label={t("move_left")} disabled={i === 0} onClick={() => reorder(moveBy(order, p.id, -1))}>◀</button>
                      <button type="button" aria-label={t("move_right")} disabled={i === ghPots.length - 1} onClick={() => reorder(moveBy(order, p.id, 1))}>▶</button>
                    </div>
                  </div>
                ))}
              </div>
            </>
          )}

          {gh && pot && (
            <div style={{ marginTop: 28 }}>
              <h3 style={{ fontSize: "1.05rem", marginBottom: 8 }}>{potName(pot)} · {spName(pot)}</h3>
              <div className="row" style={{ marginBottom: 14 }}>
                <label>
                  <span>{t("pot_name")} </span>
                  <input
                    key={pot.id + (pot.name ?? "")} defaultValue={pot.name ?? ""} placeholder={`${t("pot")} ${potTag(pot)}`} maxLength={24}
                    onBlur={(e) => { if (e.target.value.trim() !== (pot.name ?? "")) run(savePotName(gh.id, pot.id, e.target.value)); }}
                    onKeyDown={(e) => { if (e.key === "Enter") e.currentTarget.blur(); }}
                  />
                </label>
                <label>
                  <span>{t("crop")} </span>
                  <select value={pot.plant} onChange={(e) => run(savePlant(gh.id, pot.id, toSpecies(e.target.value)))}>
                    {SPECIES_LIST.map((s) => <option key={s} value={s}>{t("sp_" + s)}</option>)}
                  </select>
                </label>
                <span className={`status ${liveCls(pot)}`}>{isLive(pot, now) ? t("live") : t("offline")}</span>
                <span className={`status ${healthCls(pot)}`}>
                  {!isLive(pot, now) ? t("never") : badCount(pot, now) === 0 ? t("health_ok") : t("health_n", { n: badCount(pot, now) })}
                </span>
                <span className="meta">{t("updated")}: {pot.ts ? pot.ts.toLocaleTimeString(loc) : "—"}</span>
              </div>

              <div className="card shot">
                <div className="label">{t("cam_title")}</div>
                {image ? (
                  <>
                    {/* eslint-disable-next-line @next/next/no-img-element -- a data: URL from Firestore, nothing to optimise */}
                    <img src={image.src} alt={t("cam_title")} />
                    <div className="meta">
                      {(() => {
                        const s = Math.max(0, Math.round((now - image.ts.getTime()) / 1000));
                        return `${s < 120 ? t("cam_age", { s }) : t("cam_age_min", { m: Math.round(s / 60) })}${s > 300 ? " · " + t("cam_stale") : ""}`;
                      })()}
                    </div>
                  </>
                ) : (
                  <div className="meta">{t("cam_none")}</div>
                )}
              </div>

              <div className="grid">
                {METRICS.map((m) => {
                  const v = valueOf(pot, m, now), l = levelOf(pot, m, now), r = rangeOf(pot.plant, pot.ranges, m.k);
                  return (
                    <div className="card tile" key={m.k}>
                      <div className="label">{t("m_" + m.k)}</div>
                      <div className="val">{v === null ? "—" : fmt(m, v)}<small> {m.unit}</small></div>
                      <div className={`status ${l === "ok" ? "ok" : l === null ? "off" : "warn"}`}>{t(l === null ? "st_none" : "st_" + l)}</div>{" "}
                      <span className="meta">{t("optimal")} {range(lang, r)} {m.unit}</span>
                      <RangeEditor
                        key={pot.id + m.k + r.join("-")} metric={m} range={r} custom={!!pot.ranges[m.k]} t={t} locale={loc}
                        onSave={(next) => run(saveRange(gh.id, pot.id, m.k, next))}
                      />
                    </div>
                  );
                })}
              </div>

              <h3 style={{ fontSize: "1.05rem", margin: "24px 0 8px" }}>{t("hist_title")}</h3>
              <div className="row" style={{ marginBottom: 12 }}>
                <div className="switch" role="group" aria-label={t("hist_title")}>
                  {(Object.keys(WINDOWS) as WindowKey[]).map((k) => (
                    <button key={k} className="chip" aria-pressed={win === k} onClick={() => setWin(k)}>{t("hist_" + k)}</button>
                  ))}
                </div>
                <span className="meta">{t("hist_points", { n: samples.length })}</span>
                <button className="btn" onClick={exportCsv} disabled={samples.length === 0}>{t("export")}</button>
              </div>
              {histError && !histError.denied && <div className="alert bad" role="alert">{t("conn_error", { e: histError.message })}</div>}
              <div className="grid" style={{ gridTemplateColumns: "repeat(auto-fit,minmax(300px,1fr))" }}>
                {METRICS.map((m) => (
                  <HistoryChart
                    key={m.k} points={series[m.k]} range={rangeOf(pot.plant, pot.ranges, m.k)} unit={m.unit} locale={loc}
                    fmt={(v) => fmt(m, v)} label={t("m_" + m.k)} empty={t("hist_none")}
                  />
                ))}
              </div>
            </div>
          )}
        </section>

        <section>
          <h2>{t("log_title")}</h2>
          <div className="card">
            <div className="log">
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
            </div>
          </div>
        </section>
      </main>
      <footer className="foot">{t("foot")}</footer>
    </>
  );
}
