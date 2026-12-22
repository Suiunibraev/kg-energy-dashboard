import type { Metadata, Viewport } from "next";
import { GeistMono } from "geist/font/mono";
import { GeistSans } from "geist/font/sans";
import { Prefs } from "./prefs";
import { ShareExports } from "./share";
import "./app.css";

export const metadata: Metadata = { title: "DALA" };

export const viewport: Viewport = { themeColor: "#06090d", colorScheme: "dark", viewportFit: "cover" };

/** No site header, 3D scene or energy pages: the farmer app is My Land only. */
export default function RootLayout({ children }: { children: React.ReactNode }) {
  return (
    <html lang="en" className={`${GeistSans.variable} ${GeistMono.variable}`}>
      <body className="min-h-dvh antialiased">
        <Prefs />
        <ShareExports />
        <main id="main">{children}</main>
      </body>
    </html>
  );
}
