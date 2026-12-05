import "../globals.css";

import type { ReactNode } from "react";

import { fallbackLanguage } from "@/shared/i18n";

import { WidgetProviders } from "./providers";

// Root layout for the chat widget document loaded inside the host page's iframe.
export default function WidgetLayout({ children }: { children: ReactNode }) {
  return (
    <html lang={fallbackLanguage} className="h-full overflow-hidden [scrollbar-gutter:auto]">
      <body className="h-full overflow-hidden">
        <WidgetProviders language={fallbackLanguage}>{children}</WidgetProviders>
      </body>
    </html>
  );
}
