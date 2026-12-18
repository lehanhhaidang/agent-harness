import type { DeploymentAppearanceSchema } from "@/shared/api";

export const DEFAULT_ACCENT = "#4f6ef7";
export const ACCENT_PRESETS = [
  DEFAULT_ACCENT,
  "#10b981",
  "#f43f5e",
  "#f59e0b",
  "#8b5cf6",
  "#18181b",
] as const;

export const THEMES = ["auto", "dark", "light"] as const;
export const LAUNCHERS = ["pill", "circle"] as const;
export const POSITIONS = ["right", "left"] as const;
export const RADII = ["sm", "md", "lg"] as const;

export const RADIUS_PX: Record<(typeof RADII)[number], string> = {
  sm: "10px",
  md: "16px",
  lg: "22px",
};

export const DEFAULT_APPEARANCE: Required<DeploymentAppearanceSchema> = {
  theme: "auto",
  accent_color: null,
  title: null,
  subtitle: null,
  welcome_message: null,
  starter_prompts: [],
  launcher_style: "pill",
  launcher_label: null,
  position: "right",
  radius: "md",
};
