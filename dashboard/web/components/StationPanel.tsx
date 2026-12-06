"use client";
import { Bot, ChevronDown, Droplets, Fan, FlaskConical, Waves } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { Switch } from "@/components/ui/switch";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { newCommandId, saveMode, sendCommand } from "@/lib/actions";
import { type Greenhouse, useCommands, useControlHistory, useTankHistory } from "@/lib/farm";
import { sinceOf } from "@/lib/history";
import { localeOf, translate, type Lang } from "@/lib/i18n";
import { ACTUATORS, COMMAND_TTL_S, isMode, LOW_WATER_PCT, stationOnline, type Actuator, type Advice } from "@/lib/station";
import { cn } from "@/lib/utils";
import ActuatorHistory from "./ActuatorHistory";
import HistoryChart from "./HistoryChart";

const WINDOWS = { "1h": 3_600_000, "6h": 21_600_000, "24h": 86_400_000 } as const;
type WindowKey = keyof typeof WINDOWS;
const ICON = { pump: Droplets, fan: Fan };
const TITLE = "flex items-center gap-1.5 text-xs font-normal text-muted-foreground";
const ANSWER_WAIT_MS = (COMMAND_TTL_S + 5) * 1000;

interface Props {
  gh: Greenhouse;
  lang: Lang;
  now: number;
}

// The greenhouse's water tank and its pump and fan. The switches show what the gateway reports, not what was clicked:
// they move once the gateway has really switched the relay.
export default function StationPanel({ gh, lang, now }: Props) {
  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);
  const { tank, control, desiredMode } = gh;
  const online = stationOnline(tank, control, now);
  const commands = useCommands(gh.id);
  const history = useControlHistory(gh.id);
  const [waiting, setWaiting] = useState<Partial<Record<Actuator, string>>>({}); // actuator -> command awaiting an answer
  const answered = useRef(new Set<string>());
  const mine = useRef(new Map<string, ReturnType<typeof setTimeout>>()); // commands sent from here, with their timeout

  // Tell the user once when the gateway refuses a command that was sent from this page.
  useEffect(() => {
    for (const c of commands) {
      if (!c.result || !mine.current.has(c.id) || answered.current.has(c.id)) continue;
      answered.current.add(c.id);
      clearTimeout(mine.current.get(c.id));
      if (c.result.status === "rejected") toast.error(t("err_" + (c.result.error ?? "actuator_fault")));
    }
  });
  useEffect(() => {
    const timers = mine.current;
    return () => timers.forEach(clearTimeout);
  }, []);

  const send = (a: Actuator, on: boolean) => {
    const id = newCommandId();
    setWaiting((w) => ({ ...w, [a]: id }));
    mine.current.set(id, setTimeout(() => {
      if (answered.current.has(id)) return;
      toast.error(t("err_timeout", { a: t("act_" + a) }));
      setWaiting((w) => (w[a] === id ? { ...w, [a]: undefined } : w));
    }, ANSWER_WAIT_MS));
    sendCommand(gh.id, id, a, on).catch((e: Error) => {
      clearTimeout(mine.current.get(id));
      setWaiting((w) => ({ ...w, [a]: undefined }));
      toast.error(t("save_error", { e: e.message }));
    });
  };
  const pending = (a: Actuator) => !!waiting[a] && !commands.find((c) => c.id === waiting[a])?.result;

  const mode = desiredMode ?? control?.mode ?? "manual";
  const modeWaiting = !!desiredMode && !!control && desiredMode !== control.mode;
  const low = online && tank?.level != null && tank.level < LOW_WATER_PCT;
  const faults = (sensor: string) => (online ? (tank?.faults.filter((f) => f.sensor === sensor) ?? []) : []);
  const level = online ? (tank?.level ?? null) : null;
  const tds = online ? (tank?.tds ?? null) : null;

  return (
    <div className="mb-5">
      <div className="mb-2 flex flex-wrap items-center gap-2">
        <h3 className="text-[1.05rem] font-bold">{t("st_title")}</h3>
        {(tank || control) && <Badge variant={online ? "ok" : "off"}>{online ? t("live") : t("offline")}</Badge>}
        {tank && <span className="text-sm text-muted-foreground">{t("updated")}: {tank.ts.toLocaleTimeString(loc)}</span>}
      </div>

      {!tank && !control ? (
        <p className="text-sm text-muted-foreground">{t("st_none_yet")}</p>
      ) : (
        <>
          <div className="grid gap-3.5 md:grid-cols-[1fr_1fr_1.4fr]">
            <Card size="sm">
              <CardHeader><CardTitle className={TITLE}><Waves className="size-4" />{t("st_water")}</CardTitle></CardHeader>
              <CardContent className="flex items-center gap-4">
                <div role="meter" aria-label={t("st_water")} aria-valuemin={0} aria-valuemax={100} aria-valuenow={level ?? undefined} className="relative h-20 w-11 flex-none overflow-hidden rounded-md border-2 border-border bg-muted">
                  <div className={cn("absolute inset-x-0 bottom-0 transition-[height] duration-700", low ? "bg-warning" : "bg-primary/70")} style={{ height: `${level ?? 0}%` }} />
                </div>
                <div>
                  <div className={cn("text-[2rem] leading-tight font-bold", low && "text-warning")}>{level === null ? "—" : level.toFixed(0)}<small className="text-sm font-normal text-muted-foreground"> %</small></div>
                  {level !== null && <Badge variant={low ? "warn" : "ok"}>{low ? t("st_low_water") : t("st_ok_water")}</Badge>}
                  {online && tank?.distance != null && <div className="text-xs text-muted-foreground">{t("st_distance", { d: tank.distance.toFixed(1) })}</div>}
                  {faults("ultrasonic").map((f) => <Badge key={f.code} variant="bad">{t("sensor_" + f.sensor)}: {t("code_" + f.code)}</Badge>)}
                </div>
              </CardContent>
            </Card>

            <Card size="sm">
              <CardHeader><CardTitle className={TITLE}><FlaskConical className="size-4" />{t("st_tds")}</CardTitle></CardHeader>
              <CardContent>
                <div className="text-[2rem] leading-tight font-bold">{tds === null ? "—" : Math.round(tds).toLocaleString(loc)}<small className="text-sm font-normal text-muted-foreground"> ppm</small></div>
                {faults("tds").map((f) => <Badge key={f.code} variant="bad">{t("sensor_" + f.sensor)}: {t("code_" + f.code)}</Badge>)}
              </CardContent>
            </Card>

            <Card size="sm">
              <CardHeader><CardTitle className={TITLE}>{t("st_control")}</CardTitle></CardHeader>
              <CardContent className="space-y-2.5">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className="text-sm">{t("st_mode")}</span>
                  <ToggleGroup type="single" variant="outline" size="sm" value={mode} onValueChange={(v) => { if (isMode(v)) saveMode(gh.id, v).catch((e: Error) => toast.error(t("save_error", { e: e.message }))); }} aria-label={t("st_mode")}>
                    <ToggleGroupItem value="auto">{t("mode_auto")}</ToggleGroupItem>
                    <ToggleGroupItem value="manual">{t("mode_manual")}</ToggleGroupItem>
                  </ToggleGroup>
                </div>
                {ACTUATORS.map((a) => {
                  const Icon = ICON[a], on = !!control?.[a], busy = pending(a);
                  // Only when the history agrees with the state shown: the two documents arrive separately.
                  const since = online && history.states.at(-1)?.[a] === on ? sinceOf(history.states, a) : null;
                  return (
                    <div key={a} className="flex items-center justify-between gap-2">
                      <div>
                        <label htmlFor={`${gh.id}-${a}`} className="flex items-center gap-2 text-sm"><Icon className={cn("size-4", online && on ? "text-primary" : "text-muted-foreground")} />{t("act_" + a)}</label>
                        {since && <div className="pl-6 text-xs text-muted-foreground">{t(on ? "act_since_on" : "act_since_off", { t: since.toLocaleTimeString(loc) })}</div>}
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-xs text-muted-foreground" role="status">{busy ? t("st_sending") : online && control ? (on ? t("st_on") : t("st_off")) : "—"}</span>
                        <Switch id={`${gh.id}-${a}`} checked={online && on} disabled={!online || !control || control.mode !== "manual" || mode !== "manual" || busy} onCheckedChange={(v) => send(a, v)} />
                      </div>
                    </div>
                  );
                })}
                {online && control?.pumpReason && <p className="text-xs text-warning">{t("why_" + control.pumpReason)}</p>}
                {mode === "auto" && <AiPanel control={control} lang={lang} online={online} />}
                {modeWaiting && <p className="text-xs text-muted-foreground">{t("st_mode_wait")}</p>}
                {!online ? <p className="text-xs text-muted-foreground">{t("st_offline_hint")}</p> : mode === "auto" && <p className="text-xs text-muted-foreground">{t("st_auto_hint")}</p>}
              </CardContent>
            </Card>
          </div>
          <ActuatorHistory states={history.states} error={history.error} until={online ? now : Math.max(tank?.ts.getTime() ?? 0, control?.ts.getTime() ?? 0)} lang={lang} />
          <TankHistory gatewayId={gh.id} lang={lang} now={now} />
        </>
      )}
    </div>
  );
}

const ADVICE_VARIANT: Record<Advice, "ok" | "warn" | "off"> = { more: "ok", less: "warn", same: "off" };

// In auto mode: shows whether AI advice (gateway/ai.py) is shifting the switching points right now, and why.
function AiPanel({ control, lang, online }: { control: Greenhouse["control"]; lang: Lang; online: boolean }) {
  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);
  if (!online || !control || control.mode !== "auto") return null;
  const advice = control.aiAdvice ?? null;
  const meta = advice
    ? [advice.model && t("st_ai_by", { m: advice.model }), advice.at && t("st_ai_at", { t: advice.at.toLocaleTimeString(loc) })].filter(Boolean).join(" · ")
    : "";
  const items = advice
    ? [
        { key: "water", label: t("st_ai_water"), value: advice.watering, confidence: advice.wateringConfidence },
        { key: "vent", label: t("st_ai_vent"), value: advice.ventilation, confidence: advice.ventilationConfidence },
      ]
    : [];

  return (
    <div className="space-y-1.5 rounded-md border border-border/70 bg-muted/40 p-2.5">
      <div className="flex items-center justify-between gap-2">
        <span className="flex items-center gap-1.5 text-sm font-medium"><Bot className="size-4 text-primary" />{t("st_ai_title")}</span>
        <Badge variant={advice ? "ok" : "off"}>{advice ? t("st_ai_active") : t("st_ai_normal")}</Badge>
      </div>
      {advice ? (
        <>
          {meta && <p className="text-xs text-muted-foreground">{meta}</p>}
          <div className="flex flex-wrap gap-1.5">
            {items.map((item) => (
              <Badge key={item.key} variant={ADVICE_VARIANT[item.value]}>
                {`${item.label}: ${t("adv_" + item.value)}${item.confidence !== null ? " " + t("adv_sure", { p: Math.round(item.confidence * 100) }) : ""}`}
              </Badge>
            ))}
          </div>
          {advice.watering === "same" && advice.ventilation === "same" ? (
            <p className="text-xs text-muted-foreground">{t("st_ai_both_same")}</p>
          ) : (
            <div className="space-y-0.5 text-xs text-foreground/90">
              <p>{t("st_ai_water_" + advice.watering)}</p>
              <p>{t("st_ai_vent_" + advice.ventilation)}</p>
            </div>
          )}
        </>
      ) : (
        <p className="text-xs text-muted-foreground">{t("st_ai_none")}</p>
      )}
    </div>
  );
}

// Loaded only while open, so the history costs no reads until someone looks at it.
function TankHistory({ gatewayId, lang, now }: { gatewayId: string; lang: Lang; now: number }) {
  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const [open, setOpen] = useState(false);
  const [win, setWin] = useState<WindowKey>("6h");
  const { samples } = useTankHistory(open ? gatewayId : null, WINDOWS[win], now);
  const series = (field: string) => samples.flatMap((s) => (typeof s.readings[field] === "number" ? [{ ts: s.ts, v: s.readings[field] as number }] : []));
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="group/tank mt-2">
      <CollapsibleTrigger asChild>
        <Button variant="ghost" size="sm" className="text-muted-foreground">
          <ChevronDown className="transition-transform group-data-[state=closed]/tank:-rotate-90" />
          {t("st_history")}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-2 space-y-3">
        <ToggleGroup type="single" variant="outline" size="sm" value={win} onValueChange={(v) => v && setWin(v as WindowKey)} aria-label={t("st_history")}>
          {(Object.keys(WINDOWS) as WindowKey[]).map((k) => <ToggleGroupItem key={k} value={k}>{t("hist_" + k)}</ToggleGroupItem>)}
        </ToggleGroup>
        <div className="grid gap-3.5 md:grid-cols-2">
          <HistoryChart points={series("water_level_pct")} unit="%" locale={localeOf(lang)} fmt={(v) => v.toFixed(0)} label={t("st_water")} empty={t("hist_none")} t={t} />
          <HistoryChart points={series("water_tds_ppm")} unit="ppm" locale={localeOf(lang)} fmt={(v) => v.toFixed(0)} label={t("st_tds")} empty={t("hist_none")} t={t} />
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}
