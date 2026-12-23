import type { EvaluationStatus } from "@/shared/api";
import type { BadgeTone } from "@/shared/ui";

export const STATUS_TONES: Record<EvaluationStatus, BadgeTone> = {
  pending: "neutral",
  running: "warning",
  completed: "success",
  failed: "danger",
  cancelled: "neutral",
};

/** Names of the variants, in order. */
export const VARIANT_NAMES = ["A", "B"] as const;

/** Links that look like the shared buttons: the main action, and a quieter one. */
export const LINK_BUTTON_CLASS =
  "inline-flex h-9 shrink-0 items-center rounded-control bg-primary px-4 text-sm font-medium text-primary-foreground hover:brightness-110";
export const QUIET_LINK_BUTTON_CLASS =
  "inline-flex h-9 shrink-0 items-center rounded-control border border-border bg-surface px-4 text-sm font-medium hover:bg-background";

/** A score from 0 to 1 with two decimals in the reader's language. */
export function scoreText(value: number, language: string, signed = false): string {
  return new Intl.NumberFormat(language, {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
    signDisplay: signed ? "exceptZero" : "auto",
  }).format(value);
}
