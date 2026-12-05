"use client";

import type { ReactNode } from "react";

import { I18nProvider, type Language } from "@/shared/i18n";
import { QueryProvider } from "@/shared/query";
import { ThemeSync } from "@/shared/theme";
import { ToastProvider } from "@/shared/ui";

export function ConsoleProviders({
  language,
  children,
}: {
  language: Language;
  children: ReactNode;
}) {
  return (
    <QueryProvider>
      <ThemeSync />
      <I18nProvider language={language}>
        <ToastProvider>{children}</ToastProvider>
      </I18nProvider>
    </QueryProvider>
  );
}
