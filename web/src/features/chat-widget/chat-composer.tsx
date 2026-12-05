"use client";

import { type FormEvent, type KeyboardEvent, useId, useState } from "react";
import { useTranslation } from "react-i18next";

import { Button, cx } from "@/shared/ui";

/** The backend accepts questions up to this length. */
const MAX_QUESTION_LENGTH = 8000;

type ComposerProps = {
  busy: boolean;
  /** A run is streaming and can be stopped. */
  canStop: boolean;
  onAsk: (query: string) => void;
  onStop: () => void;
};

/** Question box: Enter sends, Shift+Enter adds a line; Stop while an answer streams. */
export function ChatComposer({ busy, canStop, onAsk, onStop }: ComposerProps) {
  const { t } = useTranslation();
  const id = useId();
  const [draft, setDraft] = useState("");
  const query = draft.trim();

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
    <form onSubmit={send} className="flex shrink-0 items-end gap-2 border-t border-border p-3">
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
          {t("widget.stop")}
        </Button>
      ) : (
        <Button type="submit" className="min-w-20" disabled={!query}>
          {t("widget.send")}
        </Button>
      )}
    </form>
  );
}
