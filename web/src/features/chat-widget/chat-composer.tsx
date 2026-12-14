"use client";

import { Loader2, SendHorizontal, Square } from "lucide-react";
import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, cx } from "@/shared/ui";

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

/** Question box: Enter sends, Shift+Enter adds a line; Stop while an answer streams. */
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
    <div className="shrink-0 border-t border-border">
      {refusal ? (
        <p role="status" className="px-3 pt-2 text-xs text-muted">
          {refusal.code === "too_many_active_runs"
            ? t("widget.refused.busy")
            : t("widget.refused.rateLimited", { count: refusal.retryAfterSeconds })}
        </p>
      ) : null}
      <form onSubmit={send} className="flex items-end gap-2 p-3">
        <label htmlFor={id} className="sr-only">
          {t("widget.question")}
        </label>
        <textarea
          id={id}
          value={draft}
          onChange={(event) => setDraft(event.target.value)}
          onKeyDown={onKeyDown}
          rows={2}
          maxLength={MAX_QUESTION_LENGTH}
          placeholder={t("widget.placeholder")}
          className={cx(
            "min-h-10 flex-1 resize-none rounded-control border border-border bg-surface px-3 py-2 text-sm",
            "placeholder:text-muted",
          )}
        />
        {busy ? (
          <Button variant="secondary" className="min-w-20" disabled={!canStop} onClick={onStop}>
            <ReplyActivityIcon canStop={canStop} />
            {t("widget.stop")}
          </Button>
        ) : (
          <Button type="submit" className="min-w-20" disabled={!query}>
            <SendHorizontal size={15} aria-hidden="true" className="shrink-0" />
            {t("widget.send")}
          </Button>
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
