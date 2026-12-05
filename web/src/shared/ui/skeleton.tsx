import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export type SkeletonProps = Omit<ComponentProps<"span">, "className"> & {
  className?: string;
};

/** Neutral pulsing placeholder bar; defaults to `h-4 w-full` unless sized via `className`. */
export function Skeleton({ className, ...props }: SkeletonProps) {
  const hasHeight = className ? /\b(h|size)-\S+/.test(className) : false;
  const hasWidth = className ? /\b(w|size)-\S+/.test(className) : false;
  return (
    <span
      aria-hidden="true"
      className={cx(
        "block animate-pulse rounded-control bg-muted/25 motion-reduce:animate-none",
        !hasHeight && "h-4",
        !hasWidth && "w-full",
        className,
      )}
      {...props}
    />
  );
}

const LINE_WIDTHS = ["w-3/5", "w-4/5", "w-2/3", "w-1/2"] as const;

/** Stacked skeleton bars with an accessible `role="status"` announcement. */
export function SkeletonLines({
  rows = 3,
  label,
  className,
}: {
  rows?: number;
  label: string;
  className?: string;
}) {
  return (
    <div role="status" aria-label={label} className={cx("flex flex-col gap-2.5 py-1", className)}>
      {Array.from({ length: rows }, (_, index) => (
        <Skeleton key={index} className={cx("h-4", LINE_WIDTHS[index % LINE_WIDTHS.length])} />
      ))}
    </div>
  );
}

/** Placeholder rows matching data table spacing while a query loads. */
export function TableSkeleton({
  rows = 3,
  columns = 4,
  label,
}: {
  rows?: number;
  columns?: number;
  label: string;
}) {
  return (
    <div role="status" aria-label={label} className="flex flex-col divide-y divide-border">
      {Array.from({ length: rows }, (_, row) => (
        <div key={row} className="flex items-center gap-4 py-3">
          {Array.from({ length: columns }, (__, col) => (
            <Skeleton
              key={col}
              className={cx("h-4", col === 0 ? "w-40" : "w-20", col === columns - 1 && "ml-auto")}
            />
          ))}
        </div>
      ))}
    </div>
  );
}

/** Bordered panel placeholder matching `Panel` dimensions during page load. */
export function PanelSkeleton({ lines = 3, label }: { lines?: number; label?: string }) {
  return (
    <div
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : "true"}
      className="flex flex-col gap-4 rounded-panel border border-border bg-surface p-6"
    >
      <div className="flex flex-col gap-2">
        <Skeleton className="h-5 w-44" />
        <Skeleton className="h-3.5 w-72 max-w-full" />
      </div>
      <div className="flex flex-col gap-2.5 pt-1">
        {Array.from({ length: lines }, (_, index) => (
          <Skeleton key={index} className={cx("h-4", LINE_WIDTHS[index % LINE_WIDTHS.length])} />
        ))}
      </div>
    </div>
  );
}

/** Labelled control placeholder matching `Field` / `SelectField` height; keeps `FormData` value when `name` is set. */
export function FieldSkeleton({
  label,
  description,
  name,
  defaultValue,
}: {
  label: ReactNode;
  description?: ReactNode;
  name?: string;
  defaultValue?: string;
}) {
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-sm font-medium">{label}</span>
      {name ? <input type="hidden" name={name} value={defaultValue ?? ""} /> : null}
      <Skeleton className="h-9 w-full" />
      {description ? <span className="text-xs text-muted">{description}</span> : null}
    </div>
  );
}
