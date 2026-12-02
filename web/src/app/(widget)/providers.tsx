"use client";

import type { ReactNode } from "react";

import { I18nProvider, type Language } from "@/shared/i18n";
import { QueryProvider } from "@/shared/query";

export function WidgetProviders({
  language,
  children,
}: {
  language: Language;
  children: ReactNode;
}) {
  return (
    <QueryProvider>
      <I18nProvider language={language}>{children}</I18nProvider>
    </QueryProvider>
  );
}
