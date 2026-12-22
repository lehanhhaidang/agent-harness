"use client";

import {
  BoxSelect,
  Network,
  ClipboardPaste,
  Copy,
  CopyPlus,
  Maximize2,
  Plus,
  Power,
  Scissors,
  Trash2,
} from "lucide-react";
import { useMemo } from "react";
import { useTranslation } from "react-i18next";

import { MenuContent, MenuItem, MenuRoot, MenuSeparator } from "@/shared/ui";

export type MenuTarget = { x: number; y: number; on: "steps" | "canvas" };

export type CanvasMenuProps = {
  target: MenuTarget | null;
  onClose: () => void;
  /** Null when several steps are selected. */
  onOpen: (() => void) | null;
  /** Notes can only be deleted from here. */
  onlyNotes: boolean;
  onCopy: () => void;
  onCut: () => void;
  onDuplicate: () => void;
  /** Null when none of the selected steps can be turned off. */
  onToggleDisabled: (() => void) | null;
  /** Every step the toggle applies to is off. */
  disabled: boolean;
  onDelete: () => void;
  onAdd: () => void;
  onPaste: () => void;
  onSelectAll: () => void;
  onTidy: () => void;
};

/** The right-click menu of the selected steps, or of the empty canvas. */
export function CanvasMenu({ target, onClose, ...actions }: CanvasMenuProps) {
  const { t } = useTranslation();
  const x = target?.x ?? 0;
  const y = target?.y ?? 0;
  const anchor = useMemo(() => ({ getBoundingClientRect: () => new DOMRect(x, y, 0, 0) }), [x, y]);
  return (
    <MenuRoot open={target !== null} onOpenChange={(open) => !open && onClose()}>
      <MenuContent anchor={anchor} align="start" side="bottom">
        {target?.on === "canvas" ? (
          <>
            <MenuItem icon={<Plus size={14} />} shortcut="+" onClick={actions.onAdd}>
              {t("workflows.editor.add")}
            </MenuItem>
            <MenuItem
              icon={<ClipboardPaste size={14} />}
              shortcut="Ctrl+V"
              onClick={actions.onPaste}
            >
              {t("workflows.canvas.paste")}
            </MenuItem>
            <MenuSeparator />
            <MenuItem icon={<Network size={14} />} onClick={actions.onTidy}>
              {t("workflows.canvas.tidy")}
            </MenuItem>
            <MenuItem
              icon={<BoxSelect size={14} />}
              shortcut="Ctrl+A"
              onClick={actions.onSelectAll}
            >
              {t("workflows.canvas.selectAll")}
            </MenuItem>
          </>
        ) : (
          <>
            {actions.onlyNotes ? null : (
              <>
                {actions.onOpen ? (
                  <MenuItem
                    icon={<Maximize2 size={14} />}
                    shortcut="Enter"
                    onClick={actions.onOpen}
                  >
                    {t("workflows.canvas.open")}
                  </MenuItem>
                ) : null}
                <MenuItem icon={<Copy size={14} />} shortcut="Ctrl+C" onClick={actions.onCopy}>
                  {t("workflows.canvas.copy")}
                </MenuItem>
                <MenuItem icon={<Scissors size={14} />} shortcut="Ctrl+X" onClick={actions.onCut}>
                  {t("workflows.canvas.cut")}
                </MenuItem>
                <MenuItem
                  icon={<CopyPlus size={14} />}
                  shortcut="Ctrl+D"
                  onClick={actions.onDuplicate}
                >
                  {t("workflows.canvas.duplicate")}
                </MenuItem>
                {actions.onToggleDisabled ? (
                  <MenuItem
                    icon={<Power size={14} />}
                    shortcut="D"
                    onClick={actions.onToggleDisabled}
                  >
                    {t(actions.disabled ? "workflows.canvas.turnOn" : "workflows.canvas.turnOff")}
                  </MenuItem>
                ) : null}
                <MenuSeparator />
              </>
            )}
            <MenuItem danger icon={<Trash2 size={14} />} shortcut="Del" onClick={actions.onDelete}>
              {t("workflows.canvas.delete")}
            </MenuItem>
          </>
        )}
      </MenuContent>
    </MenuRoot>
  );
}
