import { Dialog as BaseDialog } from "@base-ui/react/dialog";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export const DialogRoot = BaseDialog.Root;
export const DialogTrigger = BaseDialog.Trigger;
export const DialogClose = BaseDialog.Close;

const DIALOG_WIDTH = {
  md: "sm:max-w-md",
  lg: "sm:max-w-lg",
  xl: "sm:max-w-2xl",
} as const;

export type DialogContentProps = Omit<
  ComponentProps<typeof BaseDialog.Popup>,
  "className" | "title"
> & {
  title: ReactNode;
  description?: ReactNode;
  size?: keyof typeof DIALOG_WIDTH;
  className?: string;
  children?: ReactNode;
};

/** The dialog panel with backdrop, title and optional description. */
export function DialogContent({
  title,
  description,
  size = "md",
  className,
  children,
  ...props
}: DialogContentProps) {
  return (
    <BaseDialog.Portal>
      <BaseDialog.Backdrop className="popup-fade fixed inset-0 z-40 bg-backdrop backdrop-blur-[1px]" />
      <BaseDialog.Popup
        className={cx(
          "popup-fade center-on-screen z-50 w-full max-w-[calc(100vw-2rem)]",
          DIALOG_WIDTH[size],
          "max-h-[calc(100dvh-2rem)] overflow-y-auto overscroll-none",
          "rounded-panel border border-border bg-surface p-6 shadow-xl outline-hidden",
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
