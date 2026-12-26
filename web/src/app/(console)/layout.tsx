import "../globals.css";

import type { Metadata } from "next";
import type { ReactNode } from "react";

import { fallbackLanguage } from "@/shared/i18n";
import { MOVE_OLD_STORAGE_SCRIPT } from "@/shared/storage";
import { DEFAULT_THEME, THEME_INIT_SCRIPT } from "@/shared/theme/theme-script";

import { ConsoleProviders } from "./providers";

export const metadata: Metadata = {
  title: "Dawkeep",
};

// Root layout for the Admin UI. The widget has its own root layout so the
// iframe document never loads console code.
export default function ConsoleLayout({ children }: { children: ReactNode }) {
  return (
    <html lang={fallbackLanguage} data-theme={DEFAULT_THEME} suppressHydrationWarning>
      <head>
        <script dangerouslySetInnerHTML={{ __html: MOVE_OLD_STORAGE_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: THEME_INIT_SCRIPT }} />
      </head>
      <body>
        <ConsoleProviders language={fallbackLanguage}>{children}</ConsoleProviders>
      </body>
    </html>
  );
}
