"use client";

import { useEffect, useEffectEvent } from "react";

import { POLL_FOR_MS, WAITING_POLL_MS, WORKING_POLL_MS } from "./chat-constants";
import type { ChatMessage } from "./chat-reducer";

export { POLL_FOR_MS, WAITING_POLL_MS };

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
