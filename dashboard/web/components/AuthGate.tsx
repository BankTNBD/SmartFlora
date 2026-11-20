"use client";
import { useState, type ReactNode } from "react";
import Dashboard from "./Dashboard";
import { signIn, signOut, useSession } from "@/lib/auth";
import { configured } from "@/lib/firebase";
import { translate } from "@/lib/i18n";
import { useSettings } from "@/lib/settings";

// Everything behind sign-in. Whether the account is *allowed* is decided by the Firestore rules; the dashboard shows
// a "no access" page when they refuse (see Dashboard).
export default function AuthGate() {
  const [{ lang }] = useSettings();
  const t = (k: string) => translate(lang, k);
  const session = useSession();
  const [error, setError] = useState<string | null>(null);

  const screen = (body: ReactNode) => (
    <main className="wrap" style={{ paddingTop: 80, maxWidth: 520 }}>
      <div className="brand" style={{ marginBottom: 16 }}>🌱 SmartFlora</div>
      <div className="card">{body}</div>
    </main>
  );

  if (!configured) return screen(<><h1 style={{ fontSize: "1.3rem" }}>{t("config_missing")}</h1><p className="meta">{t("config_missing_hint")}</p></>);
  if (session.status === "loading") return screen(<p className="meta">{t("checking_session")}</p>);
  if (session.status === "signed-out")
    return screen(
      <>
        <h1 style={{ fontSize: "1.3rem" }}>{t("sign_in_title")}</h1>
        <p className="meta">{t("sign_in_desc")}</p>
        <button className="btn" onClick={async () => setError(await signIn())}>{t("sign_in_btn")}</button>
        {error && <div className="alert bad" role="alert" style={{ marginTop: 12 }}>{error}</div>}
      </>,
    );
  return <Dashboard user={{ email: session.user.email ?? "", signOut: () => void signOut() }} />;
}
