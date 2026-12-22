import "@fontsource-variable/anek-latin/standard.css";
import "./globals.css";
import type { Metadata, Viewport } from "next";
import { Shell } from "@/components/Shell";

const description = "Alerts on 200 large and mid-sized companies on NSE and BSE, as the news comes out. On this site and on Telegram.";
export const metadata: Metadata = { title: "News2Alert", description, openGraph: { title: "News2Alert", description } };
export const viewport: Viewport = { themeColor: "#172124" };

export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en-IN">
      <body><Shell>{children}</Shell></body>
    </html>
  );
}
