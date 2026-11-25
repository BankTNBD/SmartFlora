import type { Metadata } from "next";
import { Noto_Sans_Thai } from "next/font/google";
import "./globals.css";
import { Toaster } from "@/components/ui/sonner";
import { TooltipProvider } from "@/components/ui/tooltip";
import { cn } from "@/lib/utils";

const noto = Noto_Sans_Thai({ variable: "--font-noto", subsets: ["thai", "latin"], weight: ["400", "600", "700"] });

export const metadata: Metadata = {
  title: "SmartFlora",
  description: "Smart greenhouse dashboard",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="th" className={cn("font-sans", noto.variable)}>
      <body>
        <TooltipProvider>{children}</TooltipProvider>
        <Toaster position="bottom-right" />
      </body>
    </html>
  );
}
