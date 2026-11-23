"use client";
import Link from "next/link";
import type { ReactNode } from "react";
import { Button } from "@/components/ui/button";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { translate, type Lang } from "@/lib/i18n";
import { useSettings } from "@/lib/settings";

interface Props {
  user: { email: string; signOut: () => void };
  children: ReactNode; // the section links
}

// The bar at the top of every page: brand, section links, language switch and the signed-in account.
export default function AppHeader({ user, children }: Props) {
  const [{ lang }, update] = useSettings();
  const t = (k: string) => translate(lang, k);
  return (
    <header className="sticky top-0 z-10 border-b bg-background/95 backdrop-blur" style={{ backgroundImage: "var(--page-gradient)", backgroundAttachment: "fixed" }}>
      <div className="mx-auto flex max-w-[1280px] flex-wrap items-center gap-3 px-4 py-2.5">
        <Link href="/" className="mr-auto text-xl font-bold text-primary">🌱 SmartFlora</Link>
        <nav aria-label="Sections" className="flex gap-4 text-sm max-sm:hidden [&_a:hover]:text-primary">{children}</nav>
        <ToggleGroup type="single" variant="outline" size="sm" value={lang} onValueChange={(v) => v && update({ lang: v as Lang })} aria-label="Language">
          <ToggleGroupItem value="th">ไทย</ToggleGroupItem>
          <ToggleGroupItem value="en">EN</ToggleGroupItem>
        </ToggleGroup>
        <div className="flex items-center gap-1.5">
          <span className="text-xs text-muted-foreground">{user.email}</span>
          <Button variant="outline" size="sm" onClick={user.signOut}>{t("sign_out")}</Button>
        </div>
      </div>
    </header>
  );
}
