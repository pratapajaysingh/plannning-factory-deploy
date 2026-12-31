import "@fontsource-variable/geist";
import "./globals.css";
import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";
import { Providers } from "./providers";

export const metadata: Metadata = {
  title: { default: "Planning Factory", template: "%s | Planning Factory" },
  description: "Turns a vague client message into an approved brief, a PRD and issues your developers can start on.",
  robots: { index: false },
};
export const viewport: Viewport = { themeColor: "#0e161e" };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body className="min-h-dvh font-sans antialiased">
        <Providers>{children}</Providers>
      </body>
    </html>
  );
}
