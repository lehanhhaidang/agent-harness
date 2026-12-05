// @vitest-environment jsdom
import { cleanup, render } from "@testing-library/react";
import { createElement } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  DEFAULT_THEME,
  THEME_INIT_SCRIPT,
  THEME_STORAGE_KEY,
  ThemeSync,
  readStoredTheme,
  resolveTheme,
  setThemePreference,
} from "./index";

describe("theme", () => {
  afterEach(() => {
    cleanup();
    localStorage.clear();
    delete document.documentElement.dataset.theme;
    vi.restoreAllMocks();
  });

  it("defaults to dark when nothing or invalid data is stored", () => {
    expect(readStoredTheme()).toBe(DEFAULT_THEME);
    expect(DEFAULT_THEME).toBe("dark");
    expect(typeof THEME_INIT_SCRIPT).toBe("string");

    localStorage.setItem(THEME_STORAGE_KEY, "neon");
    expect(readStoredTheme()).toBe("dark");
  });

  it("persists the choice and updates document.documentElement.dataset.theme", () => {
    setThemePreference("light");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("light");
    expect(document.documentElement.dataset.theme).toBe("light");

    setThemePreference("dark");
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("re-applies stored dark theme onto html[data-theme] when ThemeSync mounts", () => {
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    delete document.documentElement.dataset.theme;

    render(createElement(ThemeSync));
    expect(document.documentElement.dataset.theme).toBe("dark");
  });

  it("resolves system preference from prefers-color-scheme", () => {
    const noop = vi.fn<() => void>();
    Object.defineProperty(window, "matchMedia", {
      writable: true,
      configurable: true,
      value: vi.fn<(query: string) => MediaQueryList>(() => ({
        matches: false,
        media: "(prefers-color-scheme: dark)",
        onchange: null,
        addListener: noop,
        removeListener: noop,
        addEventListener: noop,
        removeEventListener: noop,
        dispatchEvent: vi.fn<() => boolean>(() => false),
      })),
    });
    expect(resolveTheme("system")).toBe("light");
  });
});
