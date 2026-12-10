"use client";

import { useEffect, useEffectEvent } from "react";

import type { ChatMessage } from "./chat-reducer";

/** A request may wait for hours, so its state is asked for now and then (owner, 2026-12-10). */
export const WAITING_POLL_MS = 10_000;
/** A run that goes on without a stream should end soon. */
const WORKING_POLL_MS = 2_000;
/** Reopening the conversation starts over. */
export const POLL_FOR_MS = 30 * 60_000;

/** Calls `check` for every run that waits for a decision, at once and then while the page is visible. */
export function useWaitingRuns(messages: ChatMessage[], check: (runId: string) => void) {
  const open = messages.filter((m) => m.runId && (m.status === "waiting" || m.polled));
  const runIds = open.map((m) => m.runId).join(" ");
  const every = open.some((m) => m.polled) ? WORKING_POLL_MS : WAITING_POLL_MS;
  const onCheck = useEffectEvent(check);

  useEffect(() => {
    if (!runIds) return;
    const until = Date.now() + POLL_FOR_MS;
    const checkAll = () => {
      for (const runId of runIds.split(" ")) onCheck(runId);
    };
    checkAll();
    const timer = setInterval(() => {
      if (Date.now() > until) clearInterval(timer);
      else if (document.visibilityState === "visible") checkAll();
    }, every);
    return () => clearInterval(timer);
  }, [runIds, every]);
}
