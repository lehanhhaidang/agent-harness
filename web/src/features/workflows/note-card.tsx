"use client";

import type { NodeProps } from "@xyflow/react";
import { GripHorizontal, X } from "lucide-react";
import { useTranslation } from "react-i18next";

import { cx, IconButton } from "@/shared/ui";

import { useCanvasView } from "./canvas-context";
import { NOTE_GRIP_CLASS, type NoteNode } from "./graph";

/** A note on the canvas: dragged by its top bar, written in place. It is not a step and never runs. */
export function NoteCard({ id, data, selected }: NodeProps<NoteNode>) {
  const { t } = useTranslation();
  const { actions } = useCanvasView();
  return (
    <div
      className={cx(
        "flex w-56 flex-col rounded-panel border bg-surface shadow-sm",
        selected ? "border-primary" : "border-warning/40",
      )}
    >
      <div
        className={cx(
          NOTE_GRIP_CLASS,
          "flex cursor-grab items-center justify-between rounded-t-panel bg-warning/15 pl-2 active:cursor-grabbing",
        )}
      >
        <GripHorizontal size={14} aria-hidden="true" className="text-muted" />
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
        rows={4}
        value={data.text}
        onChange={(event) => actions?.editNote(id, event.target.value)}
        className="nodrag nopan nowheel w-full resize-none rounded-b-panel bg-transparent p-2 text-sm placeholder:text-muted"
      />
    </div>
  );
}
