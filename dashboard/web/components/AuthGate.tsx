"use client";
import { useState, type ReactNode } from "react";
import Dashboard from "./Dashboard";
import PlantSettings from "./PlantSettings";
import { Alert } from "@/components/ui/alert";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";
import { signIn, signOut, useSession } from "@/lib/auth";
import { configured } from "@/lib/firebase";
import { translate } from "@/lib/i18n";
import { useSettings } from "@/lib/settings";

// Everything behind sign-in. Whether the account is *allowed* is decided by the Firestore rules; the dashboard shows
// a "no access" page when they refuse (see Dashboard).
export default function AuthGate({ view = "dashboard" }: { view?: "dashboard" | "plants" }) {
  const [{ lang }] = useSettings();
  const t = (k: string) => translate(lang, k);
  const session = useSession();
  const [error, setError] = useState<string | null>(null);

  const screen = (title: string | null, body: ReactNode) => (
    <main className="mx-auto max-w-[520px] px-4 pt-20">
      <div className="mb-4 text-xl font-bold text-primary">🌱 SmartFlora</div>
      <Card>
        {title && <CardHeader><CardTitle className="text-xl">{title}</CardTitle></CardHeader>}
        <CardContent className="space-y-3">{body}</CardContent>
      </Card>
    </main>
  );

  if (!configured) return screen(t("config_missing"), <p className="text-sm text-muted-foreground">{t("config_missing_hint")}</p>);
  if (session.status === "loading") return screen(null, <p className="text-sm text-muted-foreground">{t("checking_session")}</p>);
  if (session.status === "signed-out")
    return screen(
      t("sign_in_title"),
      <>
        <CardDescription>{t("sign_in_desc")}</CardDescription>
        <Button variant="outline" onClick={async () => setError(await signIn())}>{t("sign_in_btn")}</Button>
        {error && <Alert variant="destructive">{error}</Alert>}
      </>,
    );
  const user = { email: session.user.email ?? "", signOut: () => void signOut() };
  return view === "plants" ? <PlantSettings user={user} /> : <Dashboard user={user} />;
}
