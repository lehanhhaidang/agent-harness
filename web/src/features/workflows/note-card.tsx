"use client";

import { type NodeProps, NodeResizer } from "@xyflow/react";
import { GripHorizontal, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cx, IconButton } from "@/shared/ui";

import { useCanvasView } from "./canvas-context";
import { NOTE_GRIP_CLASS, type NoteNode } from "./graph";

/** Theme colors a note can take: its border, its top bar, and the button that picks it. */
const COLORS = {
  yellow: { border: "border-warning/40", bar: "bg-warning/15", dot: "bg-warning" },
  blue: { border: "border-primary/40", bar: "bg-primary/15", dot: "bg-primary" },
  green: { border: "border-success/40", bar: "bg-success/15", dot: "bg-success" },
  red: { border: "border-danger/40", bar: "bg-danger/15", dot: "bg-danger" },
  gray: { border: "border-border", bar: "bg-foreground/6", dot: "bg-muted" },
} as const;
type NoteColor = keyof typeof COLORS;
const NAMES = Object.keys(COLORS) as NoteColor[];

const isColor = (value: string | undefined): value is NoteColor =>
  value !== undefined && Object.hasOwn(COLORS, value);

/** A note on the canvas: dragged by its top bar, written in place. It is not a step and never runs. */
export function NoteCard({ id, data, selected }: NodeProps<NoteNode>) {
  const { t } = useTranslation();
  const { actions } = useCanvasView();
  const color = isColor(data.color) ? data.color : "yellow";
  return (
    <>
      <NodeResizer
        isVisible={selected}
        minWidth={160}
        minHeight={100}
        onResizeEnd={actions?.settle}
      />
      <div
        className={cx(
          "flex h-full w-full flex-col rounded-panel border bg-surface shadow-sm",
          COLORS[color].border,
        )}
      >
        <div
          className={cx(
            NOTE_GRIP_CLASS,
            "flex shrink-0 cursor-grab items-center gap-1 rounded-t-panel pl-2 active:cursor-grabbing",
            COLORS[color].bar,
          )}
        >
          <GripHorizontal size={14} aria-hidden="true" className="mr-auto text-muted" />
          {selected ? (
            <div role="group" aria-label={t("workflows.canvas.noteColor")} className="nodrag flex">
              {NAMES.map((name) => (
                <button
                  key={name}
                  type="button"
                  aria-label={t(`workflows.canvas.noteColors.${name}`)}
                  aria-pressed={name === color}
                  onClick={() => actions?.colorNote(id, name)}
                  className="group/color flex size-6 cursor-pointer items-center justify-center rounded-full"
                >
                  <span
                    className={cx(
                      "size-3 rounded-full ring-foreground ring-offset-1 ring-offset-surface group-aria-pressed/color:ring-1",
                      COLORS[name].dot,
                    )}
                  />
                </button>
              ))}
            </div>
          ) : null}
          <IconButton
            size="sm"
            side="top"
            variant="danger"
            label={t("workflows.canvas.deleteNote")}
            className="nodrag"
            onClick={() => actions?.remove(id)}
          >
            <X size={14} aria-hidden="true" />
          </IconButton>
        </div>
        <textarea
          aria-label={t("workflows.editor.note")}
          placeholder={t("workflows.canvas.notePlaceholder")}
          value={data.text}
          onChange={(event) => actions?.editNote(id, event.target.value)}
          className="nodrag nopan nowheel min-h-0 w-full flex-1 resize-none rounded-b-panel bg-transparent p-2 text-sm placeholder:text-muted"
        />
      </div>
    </>
  );
}
