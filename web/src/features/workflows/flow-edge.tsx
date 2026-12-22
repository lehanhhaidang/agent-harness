"use client";

import { BaseEdge, EdgeLabelRenderer, type EdgeProps, getBezierPath } from "@xyflow/react";
import { Plus, Trash2 } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useTranslation } from "react-i18next";

import { cx, IconButton } from "@/shared/ui";

import { type EdgeStatus, useCanvasView } from "./canvas-context";

/** Long enough for the pointer to travel from the line to its buttons. */
const LEAVE_DELAY_MS = 300;

const LINE_CLASS: Record<NonNullable<EdgeStatus["state"]>, string> = {
  taken: "!stroke-success ![stroke-width:2]",
  failed: "!stroke-danger ![stroke-width:2]",
  running: "!stroke-primary ![stroke-width:2] [stroke-dasharray:6_4]",
  skipped: "opacity-45 [stroke-dasharray:4_4]",
};

/** A connection: how many items it carried, and buttons to insert a step into it or remove it. */
export function FlowEdge(props: EdgeProps) {
  const { t } = useTranslation();
  const { id, selected } = props;
  const { edges, actions, insertingInto } = useCanvasView();
  const { near, enter, leave } = useNear();
  const [path, x, y] = getBezierPath(props);
  const status = edges.get(id);
  const shown = near || selected || insertingInto === id;
  return (
    <>
      <g onMouseEnter={enter} onMouseLeave={leave}>
        <BaseEdge
          id={id}
          path={path}
          interactionWidth={20}
          className={cx(
            status?.state && !selected && LINE_CLASS[status.state],
            near && !status?.state && "!stroke-foreground/60",
          )}
        />
      </g>
      <EdgeLabelRenderer>
        {status?.items === undefined ? null : (
          <span
            style={{ transform: `translate(-50%, -100%) translate(${x}px, ${y - 4}px)` }}
            className={cx(
              "pointer-events-none absolute rounded bg-background px-1 text-xs font-medium tabular-nums",
              shown && actions && "opacity-0",
            )}
          >
            {t("workflows.canvas.items", { count: status.items })}
          </span>
        )}
        {actions ? (
          <div
            style={{ transform: `translate(-50%, -50%) translate(${x}px, ${y}px)` }}
            className={cx(
              "nodrag nopan absolute z-10 flex gap-1 transition-opacity duration-100 motion-reduce:transition-none",
              "focus-within:pointer-events-auto focus-within:opacity-100",
              shown ? "pointer-events-auto opacity-100" : "pointer-events-none opacity-0",
            )}
            onMouseEnter={enter}
            onMouseLeave={leave}
          >
            <IconButton
              size="sm"
              variant="secondary"
              label={t("workflows.canvas.insertHere")}
              onClick={() => actions.insert(id, { x, y })}
            >
              <Plus size={14} aria-hidden="true" />
            </IconButton>
            <IconButton
              size="sm"
              variant="secondary"
              label={t("workflows.canvas.disconnect")}
              onClick={() => actions.disconnect(id)}
            >
              <Trash2 size={14} aria-hidden="true" />
            </IconButton>
          </div>
        ) : null}
      </EdgeLabelRenderer>
    </>
  );
}

/** Whether the pointer is on the line or on its buttons, forgiving the gap between them. */
function useNear() {
  const [near, setNear] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const stop = () => {
    if (timer.current) clearTimeout(timer.current);
  };
  useEffect(() => stop, []);
  return {
    near,
    enter: () => {
      stop();
      setNear(true);
    },
    leave: () => {
      stop();
      timer.current = setTimeout(() => setNear(false), LEAVE_DELAY_MS);
    },
  };
}
