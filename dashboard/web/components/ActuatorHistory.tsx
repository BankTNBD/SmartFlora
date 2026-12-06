"use client";
import { ChevronDown } from "lucide-react";
import { useState } from "react";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import type { FarmError } from "@/lib/farm";
import { changesOf, durationParts, runsOf } from "@/lib/history";
import { localeOf, translate, type Lang } from "@/lib/i18n";
import { ACTUATORS, type Control } from "@/lib/station";

const WINDOWS = { "1h": 3_600_000, "6h": 21_600_000, "24h": 86_400_000 } as const;
type WindowKey = keyof typeof WINDOWS;
const CHANGES = 12;

interface Props {
  states: Control[]; // oldest first
  error: FarmError | null;
  until: number; // the last moment the gateway is known to have been reporting: now while it is online
  lang: Lang;
}

/** When the pump and fan ran: a timeline each, totals, and the latest switches with why. */
export default function ActuatorHistory({ states, error, until, lang }: Props) {
  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);
  const [open, setOpen] = useState(false);
  const [win, setWin] = useState<WindowKey>("6h");
  const to = Math.max(until, states.at(-1)?.ts.getTime() ?? 0);
  const from = to - WINDOWS[win];
  const time = (ms: number) => new Date(ms).toLocaleTimeString(loc, { hour: "2-digit", minute: "2-digit" });
  const length = (ms: number) => {
    const d = durationParts(ms);
    return t(d.key, d.params);
  };
  const changes = changesOf(states).slice(0, CHANGES);

  return (
    <Collapsible open={open} onOpenChange={setOpen} className="group/act mt-2">
      <CollapsibleTrigger asChild>
        <Button variant="ghost" size="sm" className="text-muted-foreground">
          <ChevronDown className="transition-transform group-data-[state=closed]/act:-rotate-90" />
          {t("act_history")}
        </Button>
      </CollapsibleTrigger>
      <CollapsibleContent className="mt-2 space-y-3">
        {error && <Alert variant="warning">{t("history_denied", { e: error.message })}</Alert>}
        <ToggleGroup type="single" variant="outline" size="sm" value={win} onValueChange={(v) => v && setWin(v as WindowKey)} aria-label={t("act_history")}>
          {(Object.keys(WINDOWS) as WindowKey[]).map((k) => <ToggleGroupItem key={k} value={k}>{t("hist_" + k)}</ToggleGroupItem>)}
        </ToggleGroup>
        {ACTUATORS.map((a) => {
          const runs = states.length ? runsOf(states, a, from, to) : [];
          const summary = t("act_summary", { n: runs.length, d: length(runs.reduce((sum, r) => sum + r.to - r.from, 0)) });
          return (
            <div key={a}>
              <div className="flex flex-wrap items-baseline justify-between gap-x-2 text-sm">
                <span>{t("act_" + a)}</span>
                <span className="text-xs text-muted-foreground">{summary}</span>
              </div>
              <div role="img" aria-label={`${t("act_" + a)}: ${summary}`} className="relative mt-1 h-4 overflow-hidden rounded bg-muted">
                {runs.map((r) => (
                  <span
                    key={r.from} title={`${time(r.from)}–${time(r.to)} · ${length(r.to - r.from)}`} className="absolute inset-y-0 min-w-0.5 bg-primary"
                    style={{ left: `${((r.from - from) / (to - from)) * 100}%`, width: `${((r.to - r.from) / (to - from)) * 100}%` }}
                  />
                ))}
              </div>
            </div>
          );
        })}
        <div className="flex justify-between text-[10px] text-muted-foreground"><span>{states.length ? time(from) : ""}</span><span>{states.length ? time(to) : ""}</span></div>
        <div>
          <div className="mb-1 text-xs text-muted-foreground">{t("act_changes")}</div>
          {changes.length === 0 && <p className="text-sm text-muted-foreground">{t("act_none")}</p>}
          <ul className="space-y-0.5 text-sm">
            {changes.map((c) => (
              <li key={`${c.ts.getTime()}-${c.actuator}`} className="flex flex-wrap items-baseline gap-x-2">
                <span className="font-mono text-xs text-muted-foreground">{c.ts.toLocaleString(loc, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit", second: "2-digit" })}</span>
                <span>{t(c.on ? "act_on" : "act_off", { a: t("act_" + c.actuator) })}</span>
                <span className="text-xs text-muted-foreground">{t("mode_" + c.mode)}</span>
                {c.reason && <span className="text-xs text-warning">{t("why_" + c.reason)}</span>}
              </li>
            ))}
          </ul>
        </div>
      </CollapsibleContent>
    </Collapsible>
  );
}
