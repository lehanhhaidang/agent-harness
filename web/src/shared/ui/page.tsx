import { Check, Loader2 } from "lucide-react";
import type { ReactNode } from "react";

import { cx } from "./class-names";
import type { SaveIndicatorState } from "./save-status";

/** Page title with an optional description and actions on the right. */
export function PageHeader({
  title,
  description,
  actions,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-center justify-between gap-4">
      <div className="flex min-w-0 flex-col gap-1">
        <h1 className="text-xl font-semibold tracking-tight">{title}</h1>
        {description ? <p className="text-sm text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/**
 * A page section separated from the previous one by a hairline instead of a box,
 * plus an optional frosted saving/saved overlay pill.
 *
 * `stack` puts the heading above the content; `split` puts heading and description in a
 * left column beside the content (settings-row layout, as in Vercel or Linear settings).
 */
export function Panel({
  title,
  description,
  actions,
  layout = "stack",
  saveState = "idle",
  savingLabel,
  savedLabel,
  className,
  children,
}: {
  title?: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  layout?: "stack" | "split";
  saveState?: SaveIndicatorState;
  savingLabel?: ReactNode;
  savedLabel?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const isSaving = saveState === "saving";
  const showOverlay = saveState === "saving" || (saveState === "saved" && Boolean(savedLabel));
  const overlay = showOverlay ? (
    <div
      role="status"
      aria-live="polite"
      className={cx(
        "absolute inset-0 z-10 flex items-center justify-center rounded-panel",
        isSaving ? "bg-background/40 backdrop-blur-[1px]" : "pointer-events-none",
      )}
    >
      <span className="inline-flex items-center gap-2 rounded-control border border-border bg-surface px-3.5 py-2 text-xs font-medium text-foreground shadow-md">
        {isSaving ? <PanelSpinner /> : <PanelCheck />}
        {isSaving ? savingLabel : savedLabel}
      </span>
    </div>
  ) : null;
  const contentClassName = cx(
    "flex min-w-0 flex-col gap-4 transition-opacity duration-150 motion-reduce:transition-none",
    isSaving && "pointer-events-none opacity-45 select-none",
  );
  const hasHeader = Boolean(title || description || actions);
  const heading =
    title || description ? (
      <div className="flex min-w-0 flex-col gap-1">
        {title ? <h2 className="text-base font-semibold">{title}</h2> : null}
        {description ? <p className="text-sm text-muted">{description}</p> : null}
      </div>
    ) : null;

  if (layout === "split") {
    return (
      <section
        aria-busy={isSaving || undefined}
        className={cx(
          "relative grid items-start gap-4 rounded-panel border border-border bg-surface p-5",
          "lg:grid-cols-[15rem_minmax(0,1fr)] lg:gap-8",
          className,
        )}
      >
        <div className="flex flex-col gap-2">
          {title || description ? (
            <div className="flex min-w-0 flex-col gap-1">
              {title ? <h2 className="text-sm font-semibold">{title}</h2> : null}
              {description ? (
                <p className="text-xs leading-relaxed text-muted">{description}</p>
              ) : null}
            </div>
          ) : null}
          {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
        </div>
        <div className={contentClassName}>{children}</div>
        {overlay}
      </section>
    );
  }

  return (
    <section
      aria-busy={isSaving || undefined}
      className={cx("relative rounded-panel border border-border bg-surface p-5", className)}
    >
      <div className={contentClassName}>
        {hasHeader ? (
          <div className="flex flex-wrap items-start justify-between gap-4">
            {heading}
            {actions ? <div className="flex flex-wrap items-center gap-2">{actions}</div> : null}
          </div>
        ) : null}
        {children}
      </div>
      {overlay}
    </section>
  );
}

/** Hairline-bordered list surface whose rows are separated by dividers. */
export function ListCard({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div
      className={cx(
        "overflow-hidden rounded-panel border border-border bg-surface divide-y divide-border",
        className,
      )}
    >
      {children}
    </div>
  );
}

function PanelSpinner() {
  return (
    <Loader2
      size={14}
      aria-hidden="true"
      className="animate-spin text-primary motion-reduce:animate-none"
    />
  );
}

function PanelCheck() {
  return <Check size={14} aria-hidden="true" className="text-primary" />;
}

/** A responsive grid of cards: one column on phones, two on tablets, three on wide screens. */
export function CardGrid({ className, children }: { className?: string; children: ReactNode }) {
  return (
    <div className={cx("grid gap-3 sm:grid-cols-2 xl:grid-cols-3", className)}>{children}</div>
  );
}

/** The look of one card in a `CardGrid`; apply it to a link or a button. */
export const GRID_CARD_CLASS = cx(
  "group flex min-h-36 flex-col gap-3 rounded-panel border border-border bg-surface p-4 text-left",
  "transition-[border-color,box-shadow,transform] duration-150",
  "hover:border-foreground/20 hover:shadow-md focus-visible:outline-2 focus-visible:outline-primary",
  "motion-safe:hover:-translate-y-0.5 motion-reduce:transition-none",
);

/** The look of a card in a `CardGrid` that is not itself clickable (it holds its own buttons). */
export const GRID_PANEL_CLASS =
  "flex min-h-36 flex-col gap-3 rounded-panel border border-border bg-surface p-4";
