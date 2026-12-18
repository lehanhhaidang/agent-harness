"use client";

import { useCallback, useEffect, useRef, useState } from "react";

export type SaveIndicatorState = "idle" | "saving" | "saved";

/** Minimum time `"saving"` stays visible so fast local responses still show tactile feedback first. */
export const MIN_SAVING_MS = 350;
/** Brief beat `"saved"` stays in the same centered pill before closing completely. */
export const SAVED_VISIBLE_MS = 550;
/** How long a Copy button shows its "Copied" feedback before resetting. */
export const COPIED_RESET_MS = 1500;

/**
 * Tracks `"saving"` → `"saved"` → `"idle"` inside a `Panel`'s centered overlay pill.
 * `"saved"` is shown briefly in the exact same pill after `markSaved()` and then closes.
 */
export function useSaveIndicator() {
  const [status, setStatus] = useState<SaveIndicatorState>("idle");
  const startedAt = useRef<number>(0);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  const clearTimer = useCallback(() => {
    if (timer.current !== null) {
      clearTimeout(timer.current);
      timer.current = null;
    }
  }, []);

  useEffect(() => clearTimer, [clearTimer]);

  const markSaving = useCallback(() => {
    clearTimer();
    startedAt.current = Date.now();
    setStatus("saving");
  }, [clearTimer]);

  const markSaved = useCallback(() => {
    clearTimer();
    const elapsed = Date.now() - startedAt.current;
    const waitMs = Math.max(0, MIN_SAVING_MS - elapsed);
    const finishToSaved = () => {
      setStatus("saved");
      timer.current = setTimeout(() => {
        timer.current = null;
        setStatus("idle");
      }, SAVED_VISIBLE_MS);
    };
    if (waitMs > 0) {
      timer.current = setTimeout(finishToSaved, waitMs);
    } else {
      finishToSaved();
    }
  }, [clearTimer]);

  const markIdle = useCallback(() => {
    clearTimer();
    setStatus("idle");
  }, [clearTimer]);

  return { status, isSaving: status === "saving", markSaving, markSaved, markIdle };
}
