"use client";

import { Panel, useReactFlow } from "@xyflow/react";
import { Maximize, ZoomIn, ZoomOut } from "lucide-react";
import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { IconButton } from "@/shared/ui";

import { FIT_PADDING } from "./viewport";

/** Zoom and fit, in the corner of the editor's canvas and of a past run's. */
export function CanvasControls({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  const { zoomIn, zoomOut, fitView } = useReactFlow();
  return (
    <Panel
      position="bottom-left"
      role="toolbar"
      aria-label={t("workflows.canvas.controls")}
      className="flex items-center gap-0.5 rounded-control border border-border bg-surface p-0.5 shadow-sm"
    >
      <IconButton
        size="sm"
        side="top"
        label={t("workflows.canvas.fit")}
        onClick={() => void fitView({ maxZoom: 1, padding: FIT_PADDING })}
      >
        <Maximize size={14} aria-hidden="true" />
      </IconButton>
      <IconButton
        size="sm"
        side="top"
        label={t("workflows.canvas.zoomOut")}
        onClick={() => void zoomOut()}
      >
        <ZoomOut size={14} aria-hidden="true" />
      </IconButton>
      <IconButton
        size="sm"
        side="top"
        label={t("workflows.canvas.zoomIn")}
        onClick={() => void zoomIn()}
      >
        <ZoomIn size={14} aria-hidden="true" />
      </IconButton>
      {children}
    </Panel>
  );
}
