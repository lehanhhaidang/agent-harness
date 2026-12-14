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
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="flex flex-wrap items-start justify-between gap-4">
      <div className="flex flex-col gap-1">
        <h1 className="text-2xl font-semibold">{title}</h1>
        {description ? <p className="text-sm text-muted">{description}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </header>
  );
}

/** A bordered section with a heading, plus an optional frosted saving/saved overlay pill. */
export function Panel({
  title,
  description,
  actions,
  saveState = "idle",
  savingLabel,
  savedLabel,
  className,
  children,
}: {
  title: ReactNode;
  description?: ReactNode;
  actions?: ReactNode;
  saveState?: SaveIndicatorState;
  savingLabel?: ReactNode;
  savedLabel?: ReactNode;
  className?: string;
  children: ReactNode;
}) {
  const isSaving = saveState === "saving";
  const showOverlay = saveState === "saving" || (saveState === "saved" && Boolean(savedLabel));

  return (
    <section
      aria-busy={isSaving || undefined}
      className={cx("relative rounded-panel border border-border bg-surface p-6", className)}
    >
      <div
        className={cx(
          "flex flex-col gap-4 transition-opacity duration-150 motion-reduce:transition-none",
          isSaving && "pointer-events-none opacity-45 select-none",
        )}
      >
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div className="flex flex-col gap-1">
            <h2 className="text-lg font-semibold">{title}</h2>
            {description ? <p className="text-sm text-muted">{description}</p> : null}
          </div>
          {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
        </div>
        {children}
      </div>
      {showOverlay ? (
        <div
          role="status"
          aria-live="polite"
          className={cx(
            "absolute inset-0 z-10 flex items-center justify-center rounded-panel",
            isSaving ? "bg-surface/40 backdrop-blur-[1px]" : "pointer-events-none",
          )}
        >
          <span className="inline-flex items-center gap-2 rounded-control border border-border bg-surface px-3.5 py-2 text-xs font-medium text-foreground shadow-md">
            {isSaving ? <PanelSpinner /> : <PanelCheck />}
            {isSaving ? savingLabel : savedLabel}
          </span>
        </div>
      ) : null}
    </section>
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
