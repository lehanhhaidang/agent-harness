"use client";

import { useSyncExternalStore } from "react";

import { LANGUAGE_CHANGE_EVENT, LANGUAGE_STORAGE_KEY } from "@/shared/storage";

import { fallbackLanguage, type Language, supportedLanguages } from "./resources";

export { LANGUAGE_STORAGE_KEY };

function isLanguage(value: string | null): value is Language {
  return value !== null && supportedLanguages.includes(value as Language);
}

export function readStoredLanguage(): Language {
  if (typeof window === "undefined") return fallbackLanguage;
  try {
    const stored = window.localStorage.getItem(LANGUAGE_STORAGE_KEY);
    return isLanguage(stored) ? stored : fallbackLanguage;
  } catch {
    return fallbackLanguage;
  }
}

export function setLanguagePreference(next: Language): void {
  try {
    window.localStorage.setItem(LANGUAGE_STORAGE_KEY, next);
  } catch {
    // Storage can be unavailable; still notify in-memory listeners.
  }
  if (typeof document !== "undefined") {
    document.documentElement.lang = next;
  }
  if (typeof window !== "undefined") {
    window.dispatchEvent(new Event(LANGUAGE_CHANGE_EVENT));
  }
}

function subscribeLanguage(callback: () => void): () => void {
  if (typeof window === "undefined") return () => {};
  window.addEventListener("storage", callback);
  window.addEventListener(LANGUAGE_CHANGE_EVENT, callback);
  return () => {
    window.removeEventListener("storage", callback);
    window.removeEventListener(LANGUAGE_CHANGE_EVENT, callback);
  };
}

/** Persisted UI language (`en` or `vi`), SSR-safe with `fallbackLanguage` server snapshot. */
export function useLanguagePreference(): {
  language: Language;
  setLanguage: (next: Language) => void;
} {
  const language = useSyncExternalStore<Language>(
    subscribeLanguage,
    readStoredLanguage,
    () => fallbackLanguage,
  );
  return { language, setLanguage: setLanguagePreference };
}
