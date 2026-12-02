import "../globals.css";

import type { Metadata } from "next";
import type { ReactNode } from "react";

import { fallbackLanguage } from "@/shared/i18n";

import { ConsoleProviders } from "./providers";

export const metadata: Metadata = {
  title: "Chatbot harness",
};

// Root layout for the Admin UI. The widget has its own root layout so the
// iframe document never loads console code.
export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return (
    <html lang={fallbackLanguage}>
      <body>
        <ConsoleProviders language={fallbackLanguage}>{children}</ConsoleProviders>
      </body>
    </html>
  );
}
