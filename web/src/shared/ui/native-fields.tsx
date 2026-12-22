import { useId, type ComponentProps, type ReactNode } from "react";

import { cx } from "./class-names";
import { inputClassName } from "./input";

type LabelledProps = {
  label: ReactNode;
  description?: ReactNode;
  /** The field's problem, shown under the control and announced when it appears. */
  error?: ReactNode;
  className?: string;
};

/** Label, control and description, wired together by id. */
function Labelled({
  id,
  label,
  description,
  error,
  className,
  children,
}: LabelledProps & { id: string; children: ReactNode }) {
  return (
    <div className={cx("flex flex-col gap-1.5", className)}>
      <label htmlFor={id} className="text-sm font-medium">
        {label}
      </label>
      {children}
      {error ? (
        <p id={`${id}-error`} role="alert" className="text-xs text-danger">
          {error}
        </p>
      ) : null}
      {description ? (
        <p id={`${id}-description`} className="text-xs text-muted">
          {description}
        </p>
      ) : null}
    </div>
  );
}

export type TextareaFieldProps = LabelledProps & Omit<ComponentProps<"textarea">, "className">;

/** A labelled multi-line text field (native `textarea`). */
export function TextareaField({
  label,
  description,
  error,
  className,
  ...props
}: TextareaFieldProps) {
  const id = useId();
  const described = [error && `${id}-error`, description && `${id}-description`].filter(Boolean);
  return (
    <Labelled id={id} label={label} description={description} error={error} className={className}>
      <textarea
        id={id}
        aria-invalid={error ? true : undefined}
        aria-describedby={described.join(" ") || undefined}
        className={cx(
          inputClassName,
          "h-auto min-h-24 py-2 font-mono",
          error ? "border-danger" : undefined,
        )}
        {...props}
      />
    </Labelled>
  );
}

/** A form-level error, announced to screen readers when it appears. */
export function FormError({ children }: { children: ReactNode }) {
  if (!children) return null;
  return (
    <p role="alert" className="text-sm text-danger">
      {children}
    </p>
  );
}
