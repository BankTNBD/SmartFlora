"use client";
import { useState } from "react";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Label } from "@/components/ui/label";
import { validRange, type Metric, type Range } from "@/lib/model";

interface Props {
  metric: Metric;
  range: Range; // the range in effect
  custom: boolean; // true when the pot overrides its plant type's range
  onSave: (range: Range | null) => void; // null = back to the plant type's range
  t: (key: string, params?: Record<string, string | number>) => string;
  locale: string;
}

// Remounted (via `key`) when the saved range changes, so the inputs always start from what is stored.
export default function RangeEditor({ metric, range, custom, onSave, t, locale }: Props) {
  const [lo, setLo] = useState(String(range[0]));
  const [hi, setHi] = useState(String(range[1]));
  const [invalid, setInvalid] = useState(false);

  const commit = () => {
    const a = Number(lo), b = Number(hi);
    if (lo.trim() === "" || hi.trim() === "" || !validRange(metric, a, b)) return setInvalid(true);
    setInvalid(false);
    if (a !== range[0] || b !== range[1]) onSave([a, b]);
  };

  const name = t("m_" + metric.k);
  return (
    <div className="mt-2 flex flex-wrap items-center gap-1.5">
      <Label className="text-sm text-muted-foreground">
        {t("range_min")}
        <Input className="h-7 w-[5.5rem]" type="number" inputMode="decimal" step="any" value={lo} aria-invalid={invalid} onChange={(e) => setLo(e.target.value)} onBlur={commit} aria-label={`${name} ${t("range_min")}`} />
      </Label>
      <Label className="text-sm text-muted-foreground">
        {t("range_max")}
        <Input className="h-7 w-[5.5rem]" type="number" inputMode="decimal" step="any" value={hi} aria-invalid={invalid} onChange={(e) => setHi(e.target.value)} onBlur={commit} aria-label={`${name} ${t("range_max")}`} />
      </Label>
      <span className="text-sm text-muted-foreground">{metric.unit} · {custom ? t("range_custom") : t("range_default")}</span>
      {custom && <Button type="button" variant="outline" size="xs" onClick={() => onSave(null)}>{t("range_reset")}</Button>}
      {invalid && (
        <span className="basis-full text-xs text-destructive" role="alert">
          {t("range_invalid", { min: metric.min.toLocaleString(locale), max: metric.max.toLocaleString(locale) })}
        </span>
      )}
    </div>
  );
}
