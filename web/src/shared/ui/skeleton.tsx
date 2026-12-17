import type { ComponentProps, ReactNode } from "react";

import { cx } from "./class-names";

export type SkeletonProps = Omit<ComponentProps<"span">, "className"> & {
  className?: string;
};

/** Shimmering placeholder bar; defaults to `h-4 w-full` unless sized via `className`. */
export function Skeleton({ className, ...props }: SkeletonProps) {
  const hasHeight = className ? /\b(h|size)-\S+/.test(className) : false;
  const hasWidth = className ? /\b(w|size)-\S+/.test(className) : false;
  return (
    <span
      aria-hidden="true"
      className={cx(
        "skeleton-shimmer block rounded-control",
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
    <div
      role="status"
      aria-label={label}
      className={cx("skeleton-reveal flex flex-col gap-2.5 py-1", className)}
    >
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
    <div
      role="status"
      aria-label={label}
      className="skeleton-reveal flex flex-col divide-y divide-border"
    >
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
      className="skeleton-reveal flex flex-col gap-4 rounded-panel border border-border bg-surface p-5"
    >
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-5 w-40" />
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

const ROW_TITLE_WIDTHS = ["w-36", "w-44", "w-32", "w-40"] as const;
const ROW_SUB_WIDTHS = ["w-48", "w-40", "w-52", "w-44"] as const;

/** Divided `ListCard` row placeholders matching Apps, Knowledge, Providers, and Deployments lists. */
export function ListCardSkeleton({
  rows = 3,
  dot = true,
  pill = true,
  label,
}: {
  rows?: number;
  dot?: boolean;
  pill?: boolean;
  label?: string;
}) {
  return (
    <div
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : "true"}
      className="skeleton-reveal divide-y divide-border overflow-hidden rounded-panel border border-border bg-surface"
    >
      {Array.from({ length: rows }, (_, index) => (
        <div key={index} className="flex items-center justify-between gap-4 px-4 py-3.5">
          <div className="flex min-w-0 flex-col gap-2">
            <div className="flex items-center gap-2.5">
              {dot ? <Skeleton className="size-2 shrink-0 rounded-full" /> : null}
              <Skeleton className={cx("h-4", ROW_TITLE_WIDTHS[index % ROW_TITLE_WIDTHS.length])} />
              {pill ? <Skeleton className="h-5 w-16 rounded" /> : null}
            </div>
            <div className={dot ? "pl-4.5" : undefined}>
              <Skeleton className={cx("h-3", ROW_SUB_WIDTHS[index % ROW_SUB_WIDTHS.length])} />
            </div>
          </div>
          <div className="flex shrink-0 items-center gap-3">
            <Skeleton className="h-5 w-16 rounded-full" />
            <Skeleton className="size-4 rounded" />
          </div>
        </div>
      ))}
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

/** Placeholders for a `CardGrid` of cards while a list loads. */
export function CardGridSkeleton({ cards = 3, label }: { cards?: number; label?: string }) {
  return (
    <div
      role={label ? "status" : undefined}
      aria-label={label}
      aria-hidden={label ? undefined : "true"}
      className="skeleton-reveal grid gap-3 sm:grid-cols-2 xl:grid-cols-3"
    >
      {Array.from({ length: cards }, (_, index) => (
        <div
          key={index}
          className="flex min-h-36 flex-col gap-3 rounded-panel border border-border bg-surface p-4"
        >
          <div className="flex items-center gap-2.5">
            <Skeleton className="size-2 shrink-0 rounded-full" />
            <Skeleton className={cx("h-4", ROW_TITLE_WIDTHS[index % ROW_TITLE_WIDTHS.length])} />
          </div>
          <Skeleton className={cx("h-3", ROW_SUB_WIDTHS[index % ROW_SUB_WIDTHS.length])} />
          <div className="mt-auto flex items-center justify-between">
            <Skeleton className="h-5 w-16 rounded-full" />
            <Skeleton className="size-4 rounded" />
          </div>
        </div>
      ))}
    </div>
  );
}
