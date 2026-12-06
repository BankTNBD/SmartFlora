"use client";
import { Alert } from "@/components/ui/alert";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import type { FarmError, GatewayAlert } from "@/lib/farm";
import { alertKey, alertStatus, type Advised } from "@/lib/history";
import { localeOf, translate, type Lang } from "@/lib/i18n";
import { METRICS } from "@/lib/model";
import { cn } from "@/lib/utils";

const DOT = { ok: "bg-primary", warn: "bg-warning", bad: "bg-destructive", off: "bg-muted-foreground" };
const UNIT: Record<string, string> = { water_low: "%", tds_low: "ppm", tds_high: "ppm" };

interface Props {
  alerts: GatewayAlert[]; // newest first
  error: FarmError | null;
  lang: Lang;
  house: (gateway: string) => string;
  pot: (gateway: string, node: string) => string;
}

/** What the gateways reported: when each problem began and ended. The same events go to Discord. */
export default function AlertHistory({ alerts, error, lang, house, pot }: Props) {
  const t = (k: string, p?: Record<string, string | number>) => translate(lang, k, p);
  const loc = localeOf(lang);

  const text = (a: GatewayAlert) => {
    const metric = METRICS.find((m) => m.k === a.metric);
    const advised = (x: Advised | null) => (x ? t("adv_" + x.advice) + (x.confidence === null ? "" : " " + t("adv_sure", { p: Math.round(x.confidence * 100) })) : "");
    const words = t(alertKey(a), { m: metric ? t("m_" + metric.k) : "", s: a.sensor ? t("sensor_" + a.sensor) : "", w: advised(a.watering), f: advised(a.ventilation) });
    const unit = metric?.unit ?? UNIT[a.kind];
    const value = a.raised && unit && a.value !== null && a.limit !== null
      ? " " + t("ev_value", { v: a.value.toLocaleString(loc, { maximumFractionDigits: 1 }), l: a.limit.toLocaleString(loc), u: unit })
      : "";
    return words + value;
  };

  return (
    <Card className="mt-3.5">
      <CardHeader>
        <CardTitle>{t("ah_title")}</CardTitle>
        <p className="text-xs text-muted-foreground">{t("ah_hint")}</p>
      </CardHeader>
      <CardContent>
        {error && <Alert variant="warning" className="mb-2">{t("history_denied", { e: error.message })}</Alert>}
        {alerts.length === 0 && !error && <p className="text-sm text-muted-foreground">{t("ah_none")}</p>}
        <ul className="max-h-56 space-y-1 overflow-y-auto pr-1 text-sm">
          {alerts.map((a) => (
            <li key={a.gateway + a.id} className="flex items-baseline gap-2">
              <span aria-hidden="true" className={cn("size-2 flex-none translate-y-[-1px] rounded-full", DOT[alertStatus(a)])} />
              <span className="flex-none font-mono text-xs text-muted-foreground">{a.ts.toLocaleString(loc, { day: "2-digit", month: "2-digit", hour: "2-digit", minute: "2-digit" })}</span>
              <span><b>{house(a.gateway)}</b>{a.kind !== "gateway_started" && a.kind !== "ai_advice" && a.kind !== "emergency_stop" && ` · ${a.nodeId ? pot(a.gateway, a.nodeId) : t("ah_tank")}`} · {text(a)}</span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}
