"use client";

import type { ColorMode } from "@xyflow/react";
import type { CSSProperties } from "react";

import { useIsHydrated, useThemePreference } from "@/shared/theme";

/** Edges in the theme's muted and primary colors, readable on light and dark backgrounds. */
export const EDGE_COLORS = {
  "--xy-edge-stroke-default": "var(--color-muted)",
  "--xy-edge-stroke-selected-default": "var(--color-primary)",
  "--xy-connectionline-stroke-default": "var(--color-primary)",
} as CSSProperties;

export const EDGE_OPTIONS = { type: "flow", style: { strokeWidth: 1.5 } };

/** The canvas follows the Admin UI's theme, not the operating system's. */
export function useCanvasColorMode(): ColorMode {
  const { resolvedTheme } = useThemePreference();
  return useIsHydrated() && resolvedTheme === "light" ? "light" : "dark";
}
