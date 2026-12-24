"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { Button, type ButtonProps, type ButtonVariant } from "./button";
import { DialogContent, DialogRoot } from "./dialog";
import { FormError } from "./native-fields";

export type FormDialogProps = {
  /** Text of the button that opens the dialog; also the submit button's text unless `submitLabel` is set. */
  label: ReactNode;
  /** Text of the submit button when it differs from the opening button (for example "Edit" opens, "Save" submits). */
  submitLabel?: ReactNode;
  /** Style of the opening button. */
  variant?: ButtonVariant;
  /** Size of the opening button. */
  size?: ButtonProps["size"];
  title: ReactNode;
  description?: ReactNode;
  cancelLabel: ReactNode;
  /** Translated error of the last submit, if it failed. */
  error?: ReactNode;
  pending: boolean;
  /** Room for forms with many fields. */
  wide?: boolean;
  /** Called when the dialog opens, e.g. to clear the last mutation error. */
  onOpen?: () => void;
  /** Gets the submitted values and a function that closes the dialog. */
  onSubmit: (form: FormData, close: () => void) => void;
  children: ReactNode;
};

/** A button that opens a dialog holding a form: the fields, an error slot, cancel and submit. */
export function FormDialog({
  label,
  submitLabel,
  variant,
  size,
  title,
  description,
  cancelLabel,
  error,
  pending,
  wide = false,
  onOpen,
  onSubmit,
  children,
}: FormDialogProps) {
  const [open, setOpen] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    // The dialog is portaled, but React events still bubble through the component tree:
    // without this, a FormDialog placed inside another form would also submit that form.
    event.stopPropagation();
    onSubmit(new FormData(event.currentTarget), () => setOpen(false));
  }

  return (
    <>
      <Button
        variant={variant}
        size={size}
        onClick={() => {
          onOpen?.();
          setOpen(true);
        }}
      >
        {label}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent
          title={title}
          description={description}
          className={wide ? "sm:max-w-2xl!" : undefined}
        >
          <form onSubmit={submit} className="flex flex-col gap-4">
            {children}
            <FormError>{error}</FormError>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                {cancelLabel}
              </Button>
              <Button type="submit" disabled={pending}>
                {submitLabel ?? label}
              </Button>
            </div>
          </form>
        </DialogContent>
      </DialogRoot>
    </>
  );
}
