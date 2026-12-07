"use client";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Label } from "@/components/ui/label";
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select";
import { camTag, pictureAge, type Camera } from "@/lib/cameras";
import type { Pot } from "@/lib/pots";

const NONE = "none"; // a Select item cannot have an empty value

interface Props {
  cameras: Camera[];
  pots: Pot[]; // every pot of the greenhouse, the hidden ones too
  now: number;
  potName: (p: Pot) => string;
  t: (k: string, p?: Record<string, string | number>) => string;
  onPair: (cameraId: string, nodeId: string | null, others: string[]) => void;
}

/** The greenhouse's cameras and which pot each one watches. The ones watching none come first. */
export default function CameraList({ cameras, pots, now, potName, t, onPair }: Props) {
  if (cameras.length === 0) return null;
  const potOf = (c: Camera) => pots.find((p) => p.id === c.nodeId) ?? null;
  const label = (p: Pot) => `${potName(p)} · node ${p.id.slice(-4).toUpperCase()}`;
  const sorted = [...cameras].sort((a, b) => Number(!!potOf(a)) - Number(!!potOf(b)));

  return (
    <div className="mt-6">
      <h3 className="mb-1 text-[1.05rem] font-bold">{t("cams_title")}</h3>
      <p className="mb-3 text-sm text-muted-foreground">{t("cams_hint")}</p>
      <div className="grid gap-3.5 grid-cols-[repeat(auto-fill,minmax(260px,1fr))]">
        {sorted.map((c) => {
          const pot = potOf(c);
          const options = pots.filter((p) => !p.archived || p.id === c.nodeId);
          return (
            <Card key={c.id} size="sm">
              <CardContent className="flex gap-3">
                {c.image ? (
                  // eslint-disable-next-line @next/next/no-img-element -- a data: URL from Firestore, nothing to optimise
                  <img src={c.image.src} alt={`${t("cam")} ${camTag(c)}`} className="h-auto w-20 shrink-0 self-start rounded-md bg-black/5" />
                ) : null}
                <div className="min-w-0 flex-1 space-y-2">
                  <div className="font-semibold">{t("cam")} {camTag(c)}</div>
                  <Badge variant={pot ? "ok" : "warn"}>{t(pot ? "cam_paired" : "cam_unpaired")}</Badge>
                  {c.image && <div className="text-xs text-muted-foreground">{pictureAge(t, now, c.image.ts)}</div>}
                  <div className="flex flex-col gap-1.5">
                    <Label htmlFor={c.id}>{t("cam_node")}</Label>
                    <Select
                      value={pot?.id ?? NONE}
                      onValueChange={(v) => {
                        const nodeId = v === NONE ? null : v;
                        onPair(c.id, nodeId, nodeId ? cameras.filter((o) => o.id !== c.id && o.nodeId === nodeId).map((o) => o.id) : []);
                      }}
                    >
                      <SelectTrigger id={c.id} className="w-full"><SelectValue /></SelectTrigger>
                      <SelectContent>
                        <SelectItem value={NONE}>{t("cam_no_node")}</SelectItem>
                        {options.map((p) => {
                          const taken = cameras.find((o) => o.id !== c.id && o.nodeId === p.id);
                          return (
                            <SelectItem key={p.id} value={p.id}>
                              {label(p)}{taken ? ` (${t("cam_taken", { c: camTag(taken) })})` : ""}
                            </SelectItem>
                          );
                        })}
                      </SelectContent>
                    </Select>
                  </div>
                </div>
              </CardContent>
            </Card>
          );
        })}
      </div>
    </div>
  );
}
