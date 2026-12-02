import { Field as BaseField } from "@base-ui/react/field";
import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";
import { inputClassName } from "./input";

export type FieldProps = Omit<ComponentProps<typeof BaseField.Root>, "className"> & {
  /** Visible label; every field must have one. */
  label: ReactNode;
  description?: ReactNode;
  className?: string;
  children?: ReactNode;
};

/**
 * A labelled form field. Without children it renders a text control; pass a
 * custom control as children when the field needs something else.
 */
export function Field({ label, description, className, children, ...props }: FieldProps) {
  return (
    <BaseField.Root className={cx("flex flex-col gap-1.5", className)} {...props}>
      <BaseField.Label className="text-sm font-medium">{label}</BaseField.Label>
      {children ?? <FieldControl />}
      {description ? (
        <BaseField.Description className="text-xs text-muted">{description}</BaseField.Description>
      ) : null}
      <BaseField.Error className="text-xs text-danger" />
    </BaseField.Root>
  );
}

export type FieldControlProps = Omit<ComponentProps<typeof BaseField.Control>, "className"> & {
  className?: string;
};

export function FieldControl({ className, ...props }: FieldControlProps) {
  return <BaseField.Control className={cx(inputClassName, className)} {...props} />;
}
