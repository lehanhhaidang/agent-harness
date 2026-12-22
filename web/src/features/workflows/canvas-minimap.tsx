"use client";

import { MiniMap, useOnViewportChange } from "@xyflow/react";
import { useCallback, useEffect, useRef, useState } from "react";

import { cx } from "@/shared/ui";

const HIDE_AFTER_MS = 1000;

/** A map of the graph that shows only while the canvas moves, so it never covers steps at rest. */
export function CanvasMiniMap() {
  const [moving, setMoving] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const start = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    setMoving(true);
  }, []);
  const end = useCallback(() => {
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => setMoving(false), HIDE_AFTER_MS);
  }, []);
  useOnViewportChange({ onStart: start, onEnd: end });
  useEffect(
    () => () => {
      if (timer.current) clearTimeout(timer.current);
    },
    [],
  );
  return (
    <MiniMap
      aria-hidden="true"
      position="bottom-left"
      nodeColor="var(--color-muted)"
      nodeBorderRadius={12}
      maskColor="color-mix(in oklch, var(--color-background) 70%, transparent)"
      style={{ width: 160, height: 96, marginBottom: 64 }}
      className={cx(
        "pointer-events-none overflow-hidden rounded-panel border border-border !bg-surface shadow-md",
        "transition-opacity duration-200 motion-reduce:transition-none max-md:hidden",
        moving ? "opacity-100" : "opacity-0",
      )}
    />
  );
}
