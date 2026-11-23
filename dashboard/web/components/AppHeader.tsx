"use client";
import { CircleUser, LogOut, Menu, type LucideIcon } from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { Button } from "@/components/ui/button";
import {
  DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuSeparator, DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu";
import { Sheet, SheetClose, SheetContent, SheetTitle, SheetTrigger } from "@/components/ui/sheet";
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group";
import { translate, type Lang } from "@/lib/i18n";
import { useSettings } from "@/lib/settings";
import { cn } from "@/lib/utils";
import Brand from "./Brand";

/** A link in the bar: "#id" jumps to a section of this page, anything else is another page. */
export interface NavLink {
  href: string;
  label: string;
  icon: LucideIcon;
}

interface Props {
  user: { email: string; signOut: () => void };
  links: NavLink[];
}

// The section (of the "#id" links) the reader is in: the last one whose top has scrolled past the header.
function useActiveSection(hrefs: string[]) {
  const [active, setActive] = useState<string | null>(null);
  const key = hrefs.join(",");
  useEffect(() => {
    const ids = key.split(",").filter((h) => h.startsWith("#")).map((h) => h.slice(1));
    if (ids.length === 0) return;
    let timer: ReturnType<typeof setTimeout> | undefined;
    const update = () => {
      timer = undefined;
      let current: string | null = null;
      for (const id of ids) if ((document.getElementById(id)?.getBoundingClientRect().top ?? Infinity) <= 140) current = "#" + id;
      // at the very bottom the last section may be too short to reach the header, so it counts as the one being read
      if (window.innerHeight + window.scrollY >= document.documentElement.scrollHeight - 4) {
        const last = [...ids].reverse().find((id) => document.getElementById(id));
        if (last) current = "#" + last;
      }
      setActive(current);
    };
    const schedule = () => {
      timer ??= setTimeout(update, 50); // throttled: scroll fires far more often than the highlight needs to change
    };
    schedule();
    window.addEventListener("scroll", schedule, { passive: true });
    window.addEventListener("resize", schedule);
    return () => {
      clearTimeout(timer);
      window.removeEventListener("scroll", schedule);
      window.removeEventListener("resize", schedule);
    };
  }, [key]);
  return active;
}

// The bar at the top of every page: brand, links, language switch and the signed-in account.
// Below the md breakpoint the links move into a slide-out menu.
export default function AppHeader({ user, links }: Props) {
  const [{ lang }, update] = useSettings();
  const t = (k: string) => translate(lang, k);
  const pathname = usePathname();
  const section = useActiveSection(links.map((l) => l.href));
  const isActive = (l: NavLink) => (l.href.startsWith("#") ? l.href === section : l.href === pathname);

  const item = (l: NavLink, wrap?: (el: React.ReactElement) => React.ReactElement) => {
    const link = (
      <Button asChild variant="ghost" size="sm" className={cn("justify-start text-foreground hover:text-primary", isActive(l) && "bg-accent text-primary")}>
        {l.href.startsWith("#") ? <a href={l.href} aria-current={isActive(l) ? "location" : undefined}><l.icon />{l.label}</a> : <Link href={l.href} aria-current={isActive(l) ? "page" : undefined}><l.icon />{l.label}</Link>}
      </Button>
    );
    return <div key={l.href}>{wrap ? wrap(link) : link}</div>;
  };

  return (
    <header className="sticky top-0 z-10 border-b bg-background/95 backdrop-blur" style={{ backgroundImage: "var(--page-gradient)", backgroundAttachment: "fixed" }}>
      <div className="mx-auto flex max-w-[1280px] items-center gap-2 px-4 py-2">
        <Sheet>
          <SheetTrigger asChild>
            <Button variant="ghost" size="icon" className="md:hidden" aria-label={t("menu")}><Menu /></Button>
          </SheetTrigger>
          <SheetContent side="left" className="w-72 gap-2 p-4">
            <SheetTitle><Brand /></SheetTitle>
            <nav aria-label="Sections" className="mt-2 grid gap-1">
              {links.map((l) => item(l, (el) => <SheetClose asChild>{el}</SheetClose>))}
            </nav>
          </SheetContent>
        </Sheet>

        <Link href="/" className="mr-2" aria-label="SmartFlora"><Brand /></Link>
        <nav aria-label="Sections" className="hidden items-center gap-1 md:flex">{links.map((l) => item(l))}</nav>

        <div className="ml-auto flex items-center gap-2">
          <ToggleGroup type="single" variant="outline" size="sm" value={lang} onValueChange={(v) => v && update({ lang: v as Lang })} aria-label="Language">
            <ToggleGroupItem value="th">ไทย</ToggleGroupItem>
            <ToggleGroupItem value="en">EN</ToggleGroupItem>
          </ToggleGroup>
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm" aria-label={user.email}>
                <CircleUser />
                <span className="max-w-40 truncate max-lg:sr-only">{user.email}</span>
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="min-w-56">
              <DropdownMenuLabel className="font-normal">
                <div className="text-xs text-muted-foreground">{t("signed_in_as")}</div>
                <div className="truncate text-sm font-medium text-foreground">{user.email}</div>
              </DropdownMenuLabel>
              <DropdownMenuSeparator />
              <DropdownMenuItem onSelect={user.signOut}><LogOut />{t("sign_out")}</DropdownMenuItem>
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>
    </header>
  );
}
