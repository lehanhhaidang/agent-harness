"use client";

import { useEffect, useState, type ReactNode } from "react";
import { I18nextProvider } from "react-i18next";

import { createI18n } from "./create-i18n";
import { useLanguagePreference } from "./language-preference";
import type { Language } from "./resources";

export function I18nProvider({ language, children }: { language: Language; children: ReactNode }) {
  const [i18n] = useState(() => createI18n(language));
  const { language: preferred } = useLanguagePreference();

  useEffect(() => {
    if (i18n.language !== preferred) {
      void i18n.changeLanguage(preferred);
    }
    document.documentElement.lang = preferred;
  }, [i18n, preferred]);

  return <I18nextProvider i18n={i18n}>{children}</I18nextProvider>;
}
