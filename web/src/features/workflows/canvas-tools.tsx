"use client";

import { Panel } from "@xyflow/react";
import { Network, Plus, StickyNote } from "lucide-react";
import type { RefObject } from "react";
import { useTranslation } from "react-i18next";

import { SetupAgentButton } from "@/features/setup-agent";
import { IconButton } from "@/shared/ui";

/** The rail on the canvas's right edge: add a step, add a note, tidy up, open the Setup Agent. */
export function CanvasTools({
  addRef,
  onAdd,
  onNote,
  onTidy,
}: {
  /** Gets focus back when the step picker closes. */
  addRef: RefObject<HTMLButtonElement | null>;
  onAdd: () => void;
  onNote: () => void;
  onTidy: () => void;
}) {
  const { t } = useTranslation();
  return (
    <Panel
      position="top-right"
      role="toolbar"
      aria-orientation="vertical"
      aria-label={t("workflows.canvas.tools")}
      className="flex flex-col gap-2"
    >
      <IconButton
        ref={addRef}
        variant="secondary"
        side="left"
        label={t("workflows.editor.add")}
        shortcut="+"
        onClick={onAdd}
      >
        <Plus size={16} aria-hidden="true" />
      </IconButton>
      <IconButton
        variant="secondary"
        side="left"
        label={t("workflows.canvas.addNote")}
        onClick={onNote}
      >
        <StickyNote size={16} aria-hidden="true" />
      </IconButton>
      <IconButton
        variant="secondary"
        side="left"
        label={t("workflows.canvas.tidy")}
        onClick={onTidy}
      >
        <Network size={16} aria-hidden="true" />
      </IconButton>
      <SetupAgentButton />
    </Panel>
  );
}
