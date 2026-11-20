"use client";
import { useState } from "react";
import { validRange, type Metric, type Range } from "@/lib/model";

interface Props {
  metric: Metric;
  range: Range; // the range in effect
  custom: boolean; // true when the pot overrides the plant's default
  onSave: (range: Range | null) => void; // null = back to the plant's default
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

  return (
    <div className="rangeedit">
      <label>
        <span className="meta">{t("range_min")} </span>
        <input type="number" inputMode="decimal" step="any" value={lo} onChange={(e) => setLo(e.target.value)} onBlur={commit} aria-label={`${t("m_" + metric.k)} ${t("range_min")}`} />
      </label>
      <label>
        <span className="meta">{t("range_max")} </span>
        <input type="number" inputMode="decimal" step="any" value={hi} onChange={(e) => setHi(e.target.value)} onBlur={commit} aria-label={`${t("m_" + metric.k)} ${t("range_max")}`} />
      </label>
      <span className="meta">{metric.unit} · {custom ? t("range_custom") : t("range_default")}</span>
      {custom && <button className="btn" type="button" onClick={() => onSave(null)}>{t("range_reset")}</button>}
      {invalid && (
        <span className="err" role="alert">
          {t("range_invalid", { min: metric.min.toLocaleString(locale), max: metric.max.toLocaleString(locale) })}
        </span>
      )}
    </div>
  );
}
