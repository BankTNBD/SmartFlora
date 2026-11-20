import type { Metadata } from "next";
import { Noto_Sans_Thai } from "next/font/google";
import "./globals.css";

const noto = Noto_Sans_Thai({ variable: "--font-noto", subsets: ["thai", "latin"], weight: ["400", "600", "700"] });

export const metadata: Metadata = {
  title: "SmartFlora",
  description: "Smart greenhouse dashboard",
};

export default function RootLayout({ children }: LayoutProps<"/">) {
  return (
    <html lang="th" className={noto.variable}>
      <body>{children}</body>
    </html>
  );
}
