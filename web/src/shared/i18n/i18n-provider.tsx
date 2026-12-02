"use client";

import { useState, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";

import { createI18n } from "./create-i18n";
import type { Language } from "./resources";

export function I18nProvider({ language, children }: { language: Language; children: ReactNode }) {
  const [i18n] = useState(() => createI18n(language));
  return <I18nextProvider i18n={i18n}>{children}</I18nextProvider>;
}
