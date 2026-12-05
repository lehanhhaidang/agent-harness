"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { Button, type ButtonVariant } from "./button";
import { DialogContent, DialogRoot } from "./dialog";
import { Field, FieldControl } from "./field";
import { FormError } from "./native-fields";

export type TypeToConfirmDialogProps = {
  open: boolean;
  onOpenChange: (open: boolean) => void;
  title: ReactNode;
  description?: ReactNode;
  children?: ReactNode;
  /** Exact text the admin must type to unlock confirmation (e.g. knowledge base or app name). */
  expectedText: string;
  promptLabel: ReactNode;
  confirmLabel: ReactNode;
  cancelLabel: ReactNode;
  variant?: ButtonVariant;
  pending?: boolean;
  error?: ReactNode;
  onConfirm: () => void;
  onCancel?: () => void;
};

/** Modal that requires typing `expectedText` verbatim before executing a high-impact action. */
export function TypeToConfirmDialog(props: TypeToConfirmDialogProps) {
  const { open, onOpenChange, title, description, children, expectedText, promptLabel } = props;
  const { confirmLabel, cancelLabel, variant = "danger", pending = false, error } = props;
  const { onConfirm, onCancel } = props;
  const [typed, setTyped] = useState("");
  const [wasOpen, setWasOpen] = useState(open);
  if (wasOpen !== open) {
    setWasOpen(open);
    if (!open) setTyped("");
  }
  const matches = typed === expectedText;

  function handleOpenChange(nextOpen: boolean) {
    if (!nextOpen) {
      if (pending) return;
      setTyped("");
      onCancel?.();
    }
    onOpenChange(nextOpen);
  }

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    event.stopPropagation();
    if (!matches || pending) return;
    onConfirm();
  }

  return (
    <DialogRoot open={open} onOpenChange={handleOpenChange}>
      <DialogContent title={title} description={description}>
        <form onSubmit={submit} className="flex flex-col gap-4">
          {children}
          <Field label={promptLabel}>
            <FieldControl
              value={typed}
              onChange={(event) => setTyped(event.target.value)}
              placeholder={expectedText}
              autoComplete="off"
              autoFocus
            />
          </Field>
          <FormError>{error}</FormError>
          <div className="flex justify-end gap-2">
            <Button variant="secondary" disabled={pending} onClick={() => handleOpenChange(false)}>
              {cancelLabel}
            </Button>
            <Button type="submit" variant={variant} disabled={!matches || pending}>
              {pending ? "…" : confirmLabel}
            </Button>
          </div>
        </form>
      </DialogContent>
    </DialogRoot>
  );
}

export type TypeToConfirmButtonProps = Omit<
  TypeToConfirmDialogProps,
  "open" | "onOpenChange" | "children"
> & {
  /** Text of the button that opens the confirmation modal. */
  label: ReactNode;
  buttonVariant?: ButtonVariant;
  disabled?: boolean;
  children?: ReactNode;
};

/** Button that opens a `TypeToConfirmDialog` and closes it once `onConfirm` runs. */
export function TypeToConfirmButton({
  label,
  buttonVariant,
  disabled,
  variant = "danger",
  onConfirm,
  ...dialogProps
}: TypeToConfirmButtonProps) {
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant={buttonVariant ?? variant} disabled={disabled} onClick={() => setOpen(true)}>
        {label}
      </Button>
      <TypeToConfirmDialog
        {...dialogProps}
        variant={variant}
        open={open}
        onOpenChange={setOpen}
        onConfirm={() => {
          onConfirm();
          setOpen(false);
        }}
      />
    </>
  );
}
