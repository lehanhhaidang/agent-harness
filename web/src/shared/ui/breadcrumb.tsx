import { ArrowLeft, ChevronRight } from "lucide-react";
import Link from "next/link";
import type { ReactNode } from "react";

import { cx } from "./class-names";

export type BackButtonProps = {
  href: string;
  label: string;
  className?: string;
};

/** Compact icon link back to the parent page, with hover feedback and accessible label. */
export function BackButton({ href, label, className }: BackButtonProps) {
  return (
    <Link
      href={href}
      aria-label={label}
      title={label}
      className={cx(
        "inline-flex size-8 shrink-0 items-center justify-center rounded-control border border-border bg-surface text-muted",
        "transition-colors motion-reduce:transition-none",
        "hover:border-muted/60 hover:bg-background hover:text-foreground",
        className,
      )}
    >
      <ArrowLeftIcon />
    </Link>
  );
}

export type BreadcrumbItem = {
  label: ReactNode;
  href?: string;
};

export type BreadcrumbsProps = {
  items: BreadcrumbItem[];
  ariaLabel: string;
  backHref?: string;
  backLabel?: string;
  className?: string;
};

/** Accessible WAI-ARIA breadcrumb trail, optionally paired with a leading `BackButton`. */
export function Breadcrumbs({
  items,
  ariaLabel,
  backHref,
  backLabel,
  className,
}: BreadcrumbsProps) {
  return (
    <div className={cx("flex min-h-8 items-center gap-2.5", className)}>
      {backHref && backLabel ? <BackButton href={backHref} label={backLabel} /> : null}
      <nav aria-label={ariaLabel} className="min-w-0">
        <ol className="flex flex-wrap items-center gap-1.5 text-sm">
          {items.map((item, index) => {
            const isLast = index === items.length - 1;
            return (
              <li key={index} className="inline-flex min-w-0 items-center gap-1.5">
                {index > 0 ? <ChevronRightIcon /> : null}
                {item.href && !isLast ? (
                  <Link
                    href={item.href}
                    className="truncate text-muted transition-colors hover:text-foreground motion-reduce:transition-none"
                  >
                    {item.label}
                  </Link>
                ) : (
                  <span
                    aria-current={isLast ? "page" : undefined}
                    className={cx(
                      "truncate",
                      isLast ? "font-medium text-foreground" : "text-muted",
                    )}
                  >
                    {item.label}
                  </span>
                )}
              </li>
            );
          })}
        </ol>
      </nav>
    </div>
  );
}

function ArrowLeftIcon() {
  return <ArrowLeft size={16} aria-hidden="true" className="shrink-0" />;
}

function ChevronRightIcon() {
  return <ChevronRight size={14} aria-hidden="true" className="shrink-0 text-muted/60" />;
}
