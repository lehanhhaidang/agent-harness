"use client";

import { ArrowUp, Loader2, Square } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { cx } from "@/shared/ui";

import { MAX_QUESTION_LENGTH } from "./chat-constants";
import type { ChatRefusal } from "./chat-reducer";

type ComposerProps = {
  busy: boolean;
  /** A run is streaming and can be stopped. */
  canStop: boolean;
  onAsk: (query: string) => void;
  onStop: () => void;
  /** The last question the API refused (429): shown as a notice, and put back in the box. */
  refusal?: ChatRefusal | null;
};

/** Unified rounded composer: Enter sends, Shift+Enter adds a line; Stop while an answer streams. */
export function ChatComposer({ busy, canStop, onAsk, onStop, refusal }: ComposerProps) {
  const { t } = useTranslation();
  const id = useId();
  const [draft, setDraft] = useState("");
  const [restoredId, setRestoredId] = useState<string | null>(null);
  const query = draft.trim();

  if (refusal && refusal.id !== restoredId) {
    setRestoredId(refusal.id);
    if (!draft) setDraft(refusal.query);
  }

  function send(event?: FormEvent) {
    event?.preventDefault();
    if (!query || busy) return;
    onAsk(query);
    setDraft("");
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) send(event);
  }

  return (
    <div className="shrink-0 px-3 pt-1.5 pb-3">
      {refusal ? (
        <p role="status" className="px-1 pb-2 text-xs text-muted">
          {refusal.code === "too_many_active_runs"
            ? t("widget.refused.busy")
            : t("widget.refused.rateLimited", { count: refusal.retryAfterSeconds })}
        </p>
      ) : null}
      <form
        onSubmit={send}
        className={cx(
          "flex items-end gap-2 rounded-xl border border-border bg-surface px-3 py-2",
          "shadow-[inset_0_1px_2px_rgb(0_0_0/0.08)] transition-[border-color,box-shadow] duration-150",
          "focus-within:border-primary focus-within:shadow-[0_0_0_3px_color-mix(in_oklch,var(--color-primary)_16%,transparent)]",
        )}
      >
        <label htmlFor={id} className="sr-only">
          {t("widget.question")}
        </label>
        <textarea
          id={id}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          rows={1}
          maxLength={MAX_QUESTION_LENGTH}
          placeholder={t("widget.placeholder")}
          className="max-h-28 min-h-8 flex-1 resize-none bg-transparent py-1 text-sm leading-5 placeholder:text-muted focus:outline-none"
        />
        {busy ? (
          <button
            type="button"
            aria-label={t("widget.stop")}
            title={t("widget.stop")}
            disabled={!canStop}
            onClick={onStop}
            className={cx(
              "flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-lg border border-border bg-background text-foreground",
              "transition-[transform,background-color] duration-150 hover:bg-foreground/6 active:scale-95",
              "disabled:cursor-not-allowed disabled:opacity-50 motion-reduce:transition-none",
            )}
          >
            <ReplyActivityIcon canStop={canStop} />
          </button>
        ) : (
          <button
            type="submit"
            aria-label={t("widget.send")}
            title={t("widget.send")}
            disabled={!query}
            className={cx(
              "flex size-8 shrink-0 cursor-pointer items-center justify-center rounded-lg bg-primary text-primary-foreground",
              "shadow-[inset_0_1px_0_rgb(255_255_255/0.22),0_1px_2px_rgb(0_0_0/0.2)]",
              "transition-[transform,filter,opacity] duration-150 hover:brightness-110 active:scale-95",
              "disabled:cursor-not-allowed disabled:opacity-40 motion-reduce:transition-none",
            )}
          >
            <ArrowUp size={16} strokeWidth={2.2} aria-hidden="true" />
          </button>
        )}
      </form>
    </div>
  );
}

/** Visual indicator on the Stop button while the assistant is preparing or streaming a reply. */
function ReplyActivityIcon({ canStop }: { canStop: boolean }) {
  if (!canStop) {
    return (
      <Loader2
        size={14}
        aria-hidden="true"
        className="shrink-0 animate-spin text-muted motion-reduce:animate-none"
      />
    );
  }
  return (
    <span
      className="relative flex size-3.5 shrink-0 items-center justify-center"
      aria-hidden="true"
    >
      <span className="absolute inset-0 animate-ping rounded-full bg-primary/30 motion-reduce:animate-none" />
      <Square size={10} fill="currentColor" strokeWidth={0} className="relative" />
    </span>
  );
}
