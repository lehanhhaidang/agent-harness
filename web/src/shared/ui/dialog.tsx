import { Dialog as BaseDialog } from "@base-ui/react/dialog";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export const DialogRoot = BaseDialog.Root;
export const DialogTrigger = BaseDialog.Trigger;
export const DialogClose = BaseDialog.Close;

export type DialogContentProps = Omit<
  ComponentProps<typeof BaseDialog.Popup>,
  "className" | "title"
> & {
  title: ReactNode;
  description?: ReactNode;
  className?: string;
  children?: ReactNode;
};

/** The dialog panel with backdrop, title and optional description. */
export function DialogContent({
  title,
  description,
  className,
  children,
  ...props
}: DialogContentProps) {
  return (
    <BaseDialog.Portal>
      <BaseDialog.Backdrop className="fixed inset-0 bg-foreground/30" />
      <BaseDialog.Popup
        className={cx(
          "fixed top-1/2 left-1/2 w-full max-w-md -translate-x-1/2 -translate-y-1/2",
          "rounded-panel border border-border bg-surface p-6 shadow-lg",
          className,
        )}
        {...props}
      >
        <BaseDialog.Title className="text-lg font-semibold">{title}</BaseDialog.Title>
        {description ? (
          <BaseDialog.Description className="mt-1 text-sm text-muted">
            {description}
          </BaseDialog.Description>
        ) : null}
        <div className="mt-4">{children}</div>
      </BaseDialog.Popup>
    </BaseDialog.Portal>
  );
}
