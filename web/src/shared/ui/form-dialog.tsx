"use client";

import { useState, type FormEvent, type ReactNode } from "react";

import { Button } from "./button";
import { DialogContent, DialogRoot } from "./dialog";
import { FormError } from "./native-fields";

export type FormDialogProps = {
  /** Text of the button that opens the dialog; also the submit button's text. */
  label: ReactNode;
  title: ReactNode;
  description?: ReactNode;
  cancelLabel: ReactNode;
  /** Translated error of the last submit, if it failed. */
  error?: ReactNode;
  pending: boolean;
  /** Called when the dialog opens, e.g. to clear the last mutation error. */
  onOpen?: () => void;
  /** Gets the submitted values and a function that closes the dialog. */
  onSubmit: (form: FormData, close: () => void) => void;
  children: ReactNode;
};

/** A button that opens a dialog holding a form: the fields, an error slot, cancel and submit. */
export function FormDialog({
  label,
  title,
  description,
  cancelLabel,
  error,
  pending,
  onOpen,
  onSubmit,
  children,
}: FormDialogProps) {
  const [open, setOpen] = useState(false);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    onSubmit(new FormData(event.currentTarget), () => setOpen(false));
  }

  return (
    <>
      <Button
        onClick={() => {
          onOpen?.();
          setOpen(true);
        }}
      >
        {label}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent title={title} description={description}>
          <form onSubmit={submit} className="flex flex-col gap-4">
            {children}
            <FormError>{error}</FormError>
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setOpen(false)}>
                {cancelLabel}
              </Button>
              <Button type="submit" disabled={pending}>
                {label}
              </Button>
            </div>
          </form>
        </DialogContent>
      </DialogRoot>
    </>
  );
}
