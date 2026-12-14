"use client";

import { useEffect, useState } from "react";

import { STREAM_CATCH_UP_FRAMES } from "./chat-constants";

/**
 * Smooths bursty SSE `text_delta` chunks into a steady token flow while the reply is streaming,
 * and shows the full text at once as soon as streaming finishes or for completed messages.
 */
export function useStreamedText(text: string, streaming: boolean): string {
  const [shown, setShown] = useState(streaming ? 0 : text.length);

  // Sync to full length when not streaming (so a waiting -> streaming resume never rewinds),
  // and clamp if the message was reset or shortened.
  const clamped = streaming ? Math.min(shown, text.length) : text.length;
  if (clamped !== shown) setShown(clamped);

  useEffect(() => {
    if (!streaming || clamped >= text.length) return;
    const frame = requestAnimationFrame(() => {
      const step = Math.max(1, Math.ceil((text.length - clamped) / STREAM_CATCH_UP_FRAMES));
      setShown(Math.min(text.length, clamped + step));
    });
    return () => cancelAnimationFrame(frame);
  }, [streaming, clamped, text.length]);

  return streaming ? text.slice(0, clamped) : text;
}
