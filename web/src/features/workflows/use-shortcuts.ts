"use client";

import { useEffect, useEffectEvent } from "react";

export type Shortcuts = {
  undo: () => void;
  redo: () => void;
  selectAll: () => void;
  duplicate: () => void;
  toggleDisabled: () => void;
  add: () => void;
  run: () => void;
  /** Enter on a step; false when there is no single step to open. */
  open: () => boolean;
  escape: () => void;
  /** Text for the clipboard, or null to leave the event to the browser. */
  copy: () => string | null;
  cut: () => string | null;
  /** True when the text held steps. */
  paste: (text: string) => boolean;
};

/** Keys belong to the canvas unless the admin is typing, or a dialog or menu is in front. */
function isElsewhere(target: EventTarget | null) {
  return (
    target instanceof Element &&
    target.closest(
      "input, textarea, select, [contenteditable=true], [role=dialog], [role=menu], [role=listbox]",
    ) !== null
  );
}

/** The editor's keyboard shortcuts (W2, section 5). Delete belongs to the canvas itself. */
export function useShortcuts(shortcuts: Shortcuts) {
  const onKeyDown = useEffectEvent((event: KeyboardEvent) => {
    if (event.defaultPrevented || isElsewhere(event.target)) return;
    if (runShortcut(event, shortcuts)) event.preventDefault();
  });
  const onClipboard = useEffectEvent((event: ClipboardEvent) => {
    if (isElsewhere(event.target) || !event.clipboardData) return;
    if (event.type === "paste") {
      if (shortcuts.paste(event.clipboardData.getData("text/plain"))) event.preventDefault();
      return;
    }
    // Text selected on the page, such as in the output panel, is what the admin means to copy.
    if (window.getSelection()?.toString()) return;
    const text = event.type === "cut" ? shortcuts.cut() : shortcuts.copy();
    if (text === null) return;
    event.clipboardData.setData("text/plain", text);
    event.preventDefault();
  });
  useEffect(() => {
    const key = (event: KeyboardEvent) => onKeyDown(event);
    const clipboard = (event: ClipboardEvent) => onClipboard(event);
    document.addEventListener("keydown", key);
    document.addEventListener("copy", clipboard);
    document.addEventListener("cut", clipboard);
    document.addEventListener("paste", clipboard);
    return () => {
      document.removeEventListener("keydown", key);
      document.removeEventListener("copy", clipboard);
      document.removeEventListener("cut", clipboard);
      document.removeEventListener("paste", clipboard);
    };
  }, []);
}

/** Runs the shortcut for a key press; false when there is none. */
function runShortcut(event: KeyboardEvent, shortcuts: Shortcuts): boolean {
  const key = event.key.toLowerCase();
  if (event.metaKey || event.ctrlKey) {
    const withModifier: Record<string, () => void> = {
      z: event.shiftKey ? shortcuts.redo : shortcuts.undo,
      y: shortcuts.redo,
      a: shortcuts.selectAll,
      d: shortcuts.duplicate,
      enter: shortcuts.run,
    };
    withModifier[key]?.();
    return key in withModifier;
  }
  if (event.altKey) return false;
  if (key === "+" || key === "insert") {
    shortcuts.add();
    return true;
  }
  if (key === "d") {
    shortcuts.toggleDisabled();
    return true;
  }
  if (key === "escape") {
    shortcuts.escape();
    return true;
  }
  // Enter on a button inside the card presses that button.
  const onStep = event.target instanceof Element && event.target.matches(".react-flow__node");
  return key === "enter" && onStep && shortcuts.open();
}
