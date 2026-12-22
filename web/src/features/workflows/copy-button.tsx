"use client";

import { type ReactNode, useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, COPIED_RESET_MS, cx } from "@/shared/ui";

type Result = "copied" | "failed";

/** Copies text and says for a moment whether it worked. */
function useCopy(text: string) {
  const { t } = useTranslation();
  const [result, setResult] = useState<Result | null>(null);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  useEffect(() => () => clearTimeout(timer.current), []);
  const copy = async () => {
    let next: Result = "copied";
    try {
      // Missing on a page served over plain HTTP, which throws here too.
      await navigator.clipboard.writeText(text);
    } catch {
      next = "failed";
    }
    clearTimeout(timer.current);
    setResult(next);
    timer.current = setTimeout(() => setResult(null), COPIED_RESET_MS);
  };
  const message =
    result && t(result === "copied" ? "workflows.editor.copied" : "workflows.editor.copyFailed");
  return { copy, message };
}

export function CopyButton({ text, children }: { text: string; children: ReactNode }) {
  const { copy, message } = useCopy(text);
  return (
    <Button variant="secondary" onClick={copy}>
      <span aria-live="polite">{message ?? children}</span>
    </Button>
  );
}

/** The small copy button beside a field; `label` says what it copies and `text` shows on hover. */
export function CopyIcon({
  text,
  label,
  className,
  children,
}: {
  text: string;
  label: string;
  className?: string;
  children: ReactNode;
}) {
  const { copy, message } = useCopy(text);
  return (
    <button
      type="button"
      className={cx("rounded p-1 text-muted hover:bg-foreground/10", className)}
      aria-label={label}
      title={text}
      onClick={copy}
    >
      <span aria-live="polite">{message ?? children}</span>
    </button>
  );
}
