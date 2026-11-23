"use client";
import { ArrowLeft, Leaf, Plus } from "lucide-react";
import { useEffect, useId, useMemo, useState } from "react";
import { deletePlantType, savePlantType, type PlantTypeInput } from "@/lib/actions";
import { useGreenhouses, usePlantTypes, usePots } from "@/lib/farm";
import { localeOf, translate, type Lang } from "@/lib/i18n";
import { METRICS, validRange, type FullRanges, type MetricKey } from "@/lib/model";
import { BUILTIN, DEFAULT_SPECIES, HAS_FRUIT, MAX_NAME, plantName, SHAPES, type PlantModel, type PlantType, type Shape } from "@/lib/plants";
import { useSettings } from "@/lib/settings";
import { Alert } from "@/components/ui/alert";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardFooter, CardHeader, CardTitle } from "@/components/ui/card";
import { Field, FieldError, FieldGroup, FieldLabel, FieldLegend, FieldSet } from "@/components/ui/field";
import { Input } from "@/components/ui/input";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import AppHeader from "./AppHeader";
import ConfirmButton from "./ConfirmButton";
import Section from "./Section";

type T = (key: string, params?: Record<string, string | number>) => string;

interface User {
  email: string;
  signOut: () => void;
}

// Plant colours, not UI colours: they show what the 3D plant will look like.
const STEM = "#5b7f3b";

/** A small flat picture of the 3D plant for the chosen shape and colours. */
function PlantPreview({ model, label }: { model: PlantModel; label: string }) {
  const { shape, leaf, fruit } = model;
  const leafAt = (cx: number, cy: number, rx: number, ry: number, rot: number) => (
    <ellipse key={`${cx}-${cy}-${rot}`} cx={cx} cy={cy} rx={rx} ry={ry} fill={leaf} transform={`rotate(${rot} ${cx} ${cy})`} />
  );
  const pairs = (ys: number[], rx: number, ry: number, off: number) => ys.flatMap((y) => [leafAt(50 - off, y, rx, ry, -25), leafAt(50 + off, y, rx, ry, 25)]);
  return (
    <svg className="size-24 flex-none" viewBox="0 0 100 100" role="img" aria-label={label}>
      {shape === "rosette" ? (
        [[82, 36, 9], [73, 27, 8], [65, 18, 7]].map(([y, rx, ry], i) => <ellipse key={i} cx="50" cy={y} rx={rx} ry={ry} fill={leaf} stroke="rgba(255,255,255,.55)" strokeWidth="1.5" />)
      ) : (
        <>
          <line x1="50" y1="94" x2="50" y2={shape === "herb" ? 52 : 22} stroke={STEM} strokeWidth="3.5" strokeLinecap="round" />
          {shape === "fruiting" && <>{pairs([78, 62, 46, 32], 14, 5, 13)}{[[38, 58], [62, 54], [42, 72], [60, 40], [44, 46]].map(([x, y], i) => <circle key={i} cx={x} cy={y} r="5" fill={fruit} />)}</>}
          {shape === "pod" && <>{pairs([80, 62, 44], 11, 4, 11)}{[[40, 60], [60, 56], [43, 74], [58, 72], [50, 46]].map(([x, y], i) => <ellipse key={i} cx={x} cy={y} rx="2.8" ry="8" fill={fruit} />)}</>}
          {shape === "herb" && <>{pairs([82, 72, 62, 52], 12, 5, 11)}{leafAt(50, 46, 7, 10, 0)}</>}
        </>
      )}
    </svg>
  );
}

const rangeText = (r: readonly [number, number]) => [String(r[0]), String(r[1])] as [string, string];

interface FormProps {
  type: PlantType | null; // null: a new, custom type
  used: number; // pots using it
  lang: Lang;
  t: T;
  flash: boolean; // just saved
  onSave: (input: PlantTypeInput) => Promise<void>;
  onDelete?: () => Promise<void>; // delete a custom type, or restore a built-in one
  onCancel?: () => void;
}

// Remounted (via `key`) when the saved type changes, so the fields always start from what is stored.
function PlantForm({ type, used, lang, t, flash, onSave, onDelete, onCancel }: FormProps) {
  const base = type ?? { name: { th: "", en: "" }, ranges: BUILTIN[DEFAULT_SPECIES].ranges, model: { shape: "herb" as Shape, leaf: "#3f8f3a", fruit: "#d8432f" } };
  const [th, setTh] = useState(base.name.th);
  const [en, setEn] = useState(base.name.en);
  const [model, setModel] = useState<PlantModel>(base.model);
  const [ranges, setRanges] = useState(() => Object.fromEntries(METRICS.map((m) => [m.k, rangeText(base.ranges[m.k])])) as Record<MetricKey, [string, string]>);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const loc = localeOf(lang);
  const uid = useId();

  const builtin = type?.builtin ?? false;
  const parsed = METRICS.map((m) => {
    const [lo, hi] = ranges[m.k];
    const a = Number(lo), b = Number(hi);
    return { m, a, b, ok: lo.trim() !== "" && hi.trim() !== "" && validRange(m, a, b) };
  });
  const rangesOk = parsed.every((p) => p.ok);
  const nameOk = builtin || th.trim() !== "" || en.trim() !== "";
  const dirty = !type
    || th.trim() !== base.name.th || en.trim() !== base.name.en
    || model.shape !== base.model.shape || model.leaf !== base.model.leaf || model.fruit !== base.model.fruit
    || parsed.some((p) => p.a !== base.ranges[p.m.k][0] || p.b !== base.ranges[p.m.k][1]);
  const canSave = nameOk && rangesOk && dirty && !busy;
  const title = th.trim() || en.trim() || (type ? plantName([type], type.id, lang, (id) => t("sp_" + id)) : t("pt_new"));

  const act = async (f: () => Promise<void>) => {
    setBusy(true);
    try {
      await f();
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setBusy(false);
    }
  };
  const save = () =>
    act(() =>
      onSave({
        name: { th: th.trim(), en: en.trim() },
        ranges: Object.fromEntries(parsed.map((p) => [p.m.k, [p.a, p.b]])) as unknown as FullRanges,
        model,
      }),
    );

  return (
    <Card>
      <CardHeader>
        <div className="flex flex-wrap items-center gap-3">
          <PlantPreview model={model} label={`${t("pt_preview")}: ${title}`} />
          <div className="space-y-1.5">
            <CardTitle className="text-[1.1rem] font-bold">{title}</CardTitle>
            <div className="flex flex-wrap items-center gap-1.5">
              <Badge variant="off">{builtin ? t("pt_builtin") : t("pt_custom")}</Badge>
              {builtin && type?.saved && <Badge variant="warn">{t("pt_changed")}</Badge>}
              {type && <span className="text-sm text-muted-foreground">{t("pt_in_use", { n: used })}</span>}
            </div>
          </div>
        </div>
      </CardHeader>

      <CardContent>
        <div className="grid gap-4 grid-cols-[repeat(auto-fit,minmax(250px,1fr))]">
          <FieldSet className="rounded-lg border p-3">
            <FieldLegend variant="label" className="px-1.5 text-muted-foreground">{t("pt_name_th")} / {t("pt_name_en")}</FieldLegend>
            <FieldGroup className="gap-3">
              <Field>
                <FieldLabel htmlFor={`${uid}-th`}>{t("pt_name_th")}</FieldLabel>
                <Input id={`${uid}-th`} value={th} maxLength={MAX_NAME} onChange={(e) => setTh(e.target.value)} placeholder={builtin ? t("sp_" + type!.id) : ""} aria-invalid={!nameOk} />
              </Field>
              <Field>
                <FieldLabel htmlFor={`${uid}-en`}>{t("pt_name_en")}</FieldLabel>
                <Input id={`${uid}-en`} value={en} maxLength={MAX_NAME} onChange={(e) => setEn(e.target.value)} placeholder={builtin ? type!.id : ""} aria-invalid={!nameOk} />
              </Field>
              {!nameOk && <FieldError>{t("pt_name_req")}</FieldError>}
            </FieldGroup>
          </FieldSet>

          <FieldSet className="rounded-lg border p-3">
            <FieldLegend variant="label" className="px-1.5 text-muted-foreground">{t("pt_model")}</FieldLegend>
            <FieldGroup className="gap-3">
              <Field>
                <FieldLabel htmlFor={`${uid}-shape`}>{t("pt_shape")}</FieldLabel>
                <Select value={model.shape} onValueChange={(v) => setModel({ ...model, shape: v as Shape })}>
                  <SelectTrigger id={`${uid}-shape`} className="w-full"><SelectValue /></SelectTrigger>
                  <SelectContent>
                    {SHAPES.map((sh) => <SelectItem key={sh} value={sh}>{t("shape_" + sh)}</SelectItem>)}
                  </SelectContent>
                </Select>
              </Field>
              <Field orientation="horizontal" className="items-center">
                <FieldLabel htmlFor={`${uid}-leaf`} className="w-24 flex-none">{t("pt_leaf")}</FieldLabel>
                <Input id={`${uid}-leaf`} type="color" className="h-9 w-14 p-1" value={model.leaf} onChange={(e) => setModel({ ...model, leaf: e.target.value })} />
              </Field>
              {HAS_FRUIT.includes(model.shape) && (
                <Field orientation="horizontal" className="items-center">
                  <FieldLabel htmlFor={`${uid}-fruit`} className="w-24 flex-none">{t("pt_fruit")}</FieldLabel>
                  <Input id={`${uid}-fruit`} type="color" className="h-9 w-14 p-1" value={model.fruit} onChange={(e) => setModel({ ...model, fruit: e.target.value })} />
                </Field>
              )}
            </FieldGroup>
          </FieldSet>

          <FieldSet className="rounded-lg border p-3">
            <FieldLegend variant="label" className="px-1.5 text-muted-foreground">{t("pt_ranges")}</FieldLegend>
            <FieldGroup className="gap-3">
              {parsed.map(({ m, ok }) => (
                <Field key={m.k} data-invalid={!ok}>
                  <FieldLabel htmlFor={`${uid}-${m.k}-lo`}>{t("m_" + m.k)} ({m.unit})</FieldLabel>
                  <div className="flex items-center gap-2">
                    <Input
                      id={`${uid}-${m.k}-lo`} type="number" inputMode="decimal" step="any" className="w-28" value={ranges[m.k][0]} aria-invalid={!ok}
                      aria-label={`${t("m_" + m.k)} ${t("range_min")}`} onChange={(e) => setRanges({ ...ranges, [m.k]: [e.target.value, ranges[m.k][1]] })}
                    />
                    <span aria-hidden="true">–</span>
                    <Input
                      type="number" inputMode="decimal" step="any" className="w-28" value={ranges[m.k][1]} aria-invalid={!ok}
                      aria-label={`${t("m_" + m.k)} ${t("range_max")}`} onChange={(e) => setRanges({ ...ranges, [m.k]: [ranges[m.k][0], e.target.value] })}
                    />
                  </div>
                  {!ok && <FieldError>{t("range_invalid", { min: m.min.toLocaleString(loc), max: m.max.toLocaleString(loc) })}</FieldError>}
                </Field>
              ))}
            </FieldGroup>
          </FieldSet>
        </div>
        {error && <Alert variant="destructive" className="mt-3">{t("save_error", { e: error })}</Alert>}
      </CardContent>

      <CardFooter className="flex flex-wrap items-center gap-2">
        <Button type="button" disabled={!canSave} onClick={save}>{t("pt_save")}</Button>
        {onCancel && <Button type="button" variant="outline" onClick={onCancel}>{t("pt_cancel")}</Button>}
        {builtin && type?.saved && onDelete && (
          <ConfirmButton
            title={t("pt_reset")} description={t("pt_reset_confirm", { n: title })} confirm={t("pt_reset")} cancel={t("pt_cancel")}
            disabled={busy} onConfirm={() => void act(onDelete)}
          >
            {t("pt_reset")}
          </ConfirmButton>
        )}
        {!builtin && type && onDelete && (
          <ConfirmButton
            title={t("pt_delete")} description={t("pt_delete_confirm", { n: title })} confirm={t("pt_delete")} cancel={t("pt_cancel")}
            disabled={busy || used > 0} tooltip={used > 0 ? t("pt_delete_blocked") : undefined} onConfirm={() => void act(onDelete)}
          >
            {t("pt_delete")}
          </ConfirmButton>
        )}
        {used > 0 && !builtin && <span className="text-sm text-muted-foreground">{t("pt_delete_blocked")}</span>}
        {flash && <Badge variant="ok" role="status">{t("pt_saved")}</Badge>}
      </CardFooter>
    </Card>
  );
}

export default function PlantSettings({ user }: { user: User }) {
  const [{ lang }] = useSettings();
  const t: T = (k, p) => translate(lang, k, p);
  const { types, error } = usePlantTypes();
  const { greenhouses } = useGreenhouses();
  const { pots } = usePots(useMemo(() => (greenhouses ?? []).map((g) => g.id), [greenhouses]));
  const [adding, setAdding] = useState(false);
  const [flash, setFlash] = useState<string | null>(null);

  useEffect(() => {
    if (!flash) return;
    const id = setTimeout(() => setFlash(null), 3_000);
    return () => clearTimeout(id);
  }, [flash]);

  const used = useMemo(() => {
    const n: Record<string, number> = {};
    for (const ps of Object.values(pots)) for (const p of ps) n[p.plant] = (n[p.plant] ?? 0) + 1;
    return n;
  }, [pots]);

  const save = (id: string | null) => async (input: PlantTypeInput) => {
    const saved = await savePlantType(id, input);
    setFlash(saved);
    if (!id) setAdding(false);
  };

  return (
    <>
      <AppHeader
        user={user}
        links={[
          { href: "/", label: t("nav_back"), icon: ArrowLeft },
          { href: "/plants", label: t("nav_plants"), icon: Leaf },
        ]}
      />
      <main className="mx-auto max-w-[1280px] px-4 pb-16">
        <div className="pt-11 pb-5">
          <h1 className="text-[clamp(2rem,6vw,3.2rem)] leading-[1.1] font-bold">{t("pt_title")}</h1>
          <p className="mt-2 max-w-[60ch] text-[1.05rem] text-muted-foreground">{t("pt_desc")}</p>
        </div>
        {error && <Alert variant="warning">{t("pt_denied", { e: error.message })}</Alert>}
        <Section>
          <div className="mb-3.5 flex flex-wrap items-center justify-between gap-2.5">
            <span className="text-sm text-muted-foreground">{types.length}</span>
            <Button type="button" variant="outline" disabled={adding} onClick={() => setAdding(true)}><Plus />{t("pt_add")}</Button>
          </div>
          <div className="grid gap-3.5">
            {adding && <PlantForm key="new" type={null} used={0} lang={lang} t={t} flash={false} onSave={save(null)} onCancel={() => setAdding(false)} />}
            {types.map((x) => (
              <PlantForm
                key={x.id + JSON.stringify([x.name, x.ranges, x.model, x.saved])} type={x} used={used[x.id] ?? 0} lang={lang} t={t} flash={flash === x.id}
                onSave={save(x.id)} onDelete={() => deletePlantType(x.id)}
              />
            ))}
          </div>
        </Section>
      </main>
      <footer className="px-4 pt-6 pb-10 text-center text-xs text-muted-foreground">{t("foot")}</footer>
    </>
  );
}
