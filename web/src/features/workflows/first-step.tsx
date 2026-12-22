"use client";

import { Plus } from "lucide-react";
import { useTranslation } from "react-i18next";

import { CARD_SIZE } from "./node-size";

/** What an empty canvas shows: one place to add the first step. */
export function FirstStep({ onAdd }: { onAdd: () => void }) {
  const { t } = useTranslation();
  return (
    <div className="pointer-events-none absolute inset-0 z-10 flex items-center justify-center">
      <button
        type="button"
        onClick={onAdd}
        className="group pointer-events-auto flex cursor-pointer flex-col items-center gap-3 text-sm font-medium text-muted hover:text-foreground"
      >
        <span
          style={{ width: CARD_SIZE, height: CARD_SIZE }}
          className="flex items-center justify-center rounded-panel border-2 border-dashed border-border bg-surface transition-colors duration-150 group-hover:border-primary group-hover:text-primary motion-reduce:transition-none"
        >
          <Plus size={36} strokeWidth={1.5} aria-hidden="true" />
        </span>
        {t("workflows.starts.first")}
      </button>
    </div>
  );
}
