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
      <BaseDialog.Backdrop
        className={cx(
          "fixed inset-0 z-40 bg-backdrop backdrop-blur-[1px]",
          "transition-opacity duration-150 ease-out",
          "data-starting-style:opacity-0 data-ending-style:opacity-0",
          "motion-reduce:transition-none",
        )}
      />
      <BaseDialog.Popup
        className={cx(
          "fixed top-1/2 left-1/2 z-50 w-full max-w-[calc(100vw-2rem)] -translate-x-1/2 -translate-y-1/2 sm:max-w-md",
          "max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-none",
          "rounded-panel border border-border bg-surface p-6 shadow-xl outline-hidden",
          "scale-[calc(1-0.04*var(--nested-dialogs,0))] transition-[transform,scale,opacity] duration-150 ease-out",
          "data-starting-style:scale-95 data-starting-style:opacity-0",
          "data-ending-style:scale-95 data-ending-style:opacity-0",
          "motion-reduce:transition-none",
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
