"use client";

import { useState, type ReactNode } from "react";

import { Button, type ButtonVariant } from "./button";
import { DialogContent, DialogRoot } from "./dialog";

export type ConfirmButtonProps = {
  /** Text of the button that opens the confirmation. */
  children: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  confirmLabel: ReactNode;
  cancelLabel: ReactNode;
  /** Called on confirm; the dialog closes when it returns. */
  onConfirm: () => void;
  variant?: ButtonVariant;
  disabled?: boolean;
};

/** A button that asks for confirmation in a dialog before an irreversible action. */
export function ConfirmButton({
  children,
  title,
  description,
  confirmLabel,
  cancelLabel,
  onConfirm,
  variant = "danger",
  disabled,
}: ConfirmButtonProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant={variant} disabled={disabled} onClick={() => setOpen(true)}>
        {children}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent title={title} description={description}>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" onClick={() => setOpen(false)}>
              {cancelLabel}
            </Button>
            <Button
              // A quiet trigger (an icon) still confirms with a button that looks like what it does.
              variant={variant === "ghost" ? "danger" : variant}
              onClick={() => {
                onConfirm();
                setOpen(false);
              }}
            >
              {confirmLabel}
            </Button>
          </div>
        </DialogContent>
      </DialogRoot>
    </>
  );
}
