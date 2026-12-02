import enCommon from "./locales/en/common.json";
import viCommon from "./locales/vi/common.json";

export const defaultNS = "common";

/** English is the source of truth for keys; every other locale must match it. */
export const resources = {
  en: { common: enCommon },
  vi: { common: viCommon },
} as const;

export type Language = keyof typeof resources;

export const supportedLanguages = Object.keys(resources) as Language[];

export const fallbackLanguage: Language = "en";
