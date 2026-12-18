import { THEME_STORAGE_KEY } from "@/shared/storage";

export type ThemePreference = "dark" | "light" | "system";
export type ResolvedTheme = "dark" | "light";

export { THEME_STORAGE_KEY };
export const DEFAULT_THEME: ThemePreference = "dark";
export const THEME_OPTIONS: readonly ThemePreference[] = ["dark", "light", "system"];

/**
 * Pure server-safe bootstrap script string (kept out of `"use client"` modules so Server
 * Components receive the literal JS string instead of a React client reference proxy).
 */
export const THEME_INIT_SCRIPT = `(function(){try{var k="${THEME_STORAGE_KEY}",v=localStorage.getItem(k),p=(v==="light"||v==="dark"||v==="system")?v:"${DEFAULT_THEME}",t=p==="system"?(window.matchMedia("(prefers-color-scheme: dark)").matches?"dark":"light"):p;document.documentElement.dataset.theme=t;}catch(e){document.documentElement.dataset.theme="${DEFAULT_THEME}";}})();`;
