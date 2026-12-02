import { createInstance, type i18n } from "i18next";
import { initReactI18next } from "react-i18next";

import { defaultNS, fallbackLanguage, resources, type Language } from "./resources";

/** Creates an isolated i18next instance; resources are bundled, so init is synchronous. */
export function createI18n(language: Language): i18n {
  const instance = createInstance();
  void instance.use(initReactI18next).init({
    resources,
    lng: language,
    fallbackLng: fallbackLanguage,
    defaultNS,
    ns: [defaultNS],
    initAsync: false,
    interpolation: { escapeValue: false },
  });
  return instance;
}
