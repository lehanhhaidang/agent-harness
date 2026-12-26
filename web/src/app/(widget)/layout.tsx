import "../globals.css";

import type { ReactNode } from "react";

import { fallbackLanguage } from "@/shared/i18n";
import { MOVE_OLD_STORAGE_SCRIPT } from "@/shared/storage";

import { WidgetProviders } from "./providers";

// Syncs dark/light immediately before paint when embedded same-origin (e.g. Roles Try-it playground).
const SAME_ORIGIN_THEME_SCRIPT = `try{if(window.parent!==window&&window.parent.location.origin===window.location.origin){var t=window.parent.document.documentElement.dataset.theme;if(t)document.documentElement.dataset.theme=t;}}catch{}`;

// Root layout for the chat widget document loaded inside the host page's iframe.
export default function WidgetLayout({ children }: { children: ReactNode }) {
  return (
    <html
      lang={fallbackLanguage}
      suppressHydrationWarning
      className="h-full overflow-hidden [scrollbar-gutter:auto]"
    >
      <head>
        <script dangerouslySetInnerHTML={{ __html: MOVE_OLD_STORAGE_SCRIPT }} />
        <script dangerouslySetInnerHTML={{ __html: SAME_ORIGIN_THEME_SCRIPT }} />
      </head>
      <body className="h-full overflow-hidden">
        <WidgetProviders language={fallbackLanguage}>{children}</WidgetProviders>
      </body>
    </html>
  );
}
