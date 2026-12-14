"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  type MouseEvent,
  type ReactNode,
  useEffect,
  useLayoutEffect,
  useRef,
  useState,
} from "react";

import { cx } from "./class-names";

export type RouteTabItem = {
  href: string;
  label: ReactNode;
  active: boolean;
  trailing?: ReactNode;
};

export type RouteTabsProps = {
  ariaLabel: string;
  items: readonly RouteTabItem[];
  /** `underline` draws a sliding bottom bar; `pill` slides a rounded background box (row or column). */
  variant?: "underline" | "pill";
  /** Background classes for the `pill` indicator (defaults to `bg-surface shadow-xs`). */
  pillClassName?: string;
  className?: string;
};

function isPlainLeftClick(event: MouseEvent<HTMLAnchorElement>): boolean {
  return event.button === 0 && !event.metaKey && !event.ctrlKey && !event.shiftKey && !event.altKey;
}

function placeIndicator(
  nav: HTMLElement | null,
  el: HTMLAnchorElement | null | undefined,
  bar: HTMLSpanElement | null,
  variant: "underline" | "pill",
  animate: boolean,
): boolean {
  if (!nav || !el || !bar || el.offsetWidth === 0) return false;
  if (!animate) bar.style.transition = "none";
  bar.style.width = `${el.offsetWidth}px`;
  if (variant === "pill") {
    bar.style.height = `${el.offsetHeight}px`;
    bar.style.transform = `translate(${el.offsetLeft}px, ${el.offsetTop}px)`;
  } else {
    const y = el.offsetTop + el.offsetHeight - 1;
    bar.style.transform = `translate(${el.offsetLeft}px, ${y}px)`;
  }
  bar.style.opacity = "1";
  nav.dataset.measured = "true";
  if (!animate) {
    void bar.offsetWidth;
    bar.style.transition = "";
  }
  return true;
}

/**
 * Route-backed navigation tabs with an optimistic click target and a smooth sliding indicator.
 * Works across horizontal underline tab bars and responsive row/column pill menus.
 */
export function RouteTabs({
  ariaLabel,
  items,
  variant = "underline",
  pillClassName = "bg-surface shadow-xs",
  className,
}: RouteTabsProps) {
  const pathname = usePathname();
  const [pending, setPending] = useState<{ from: string; to: string } | null>(null);
  const currentHref = items.find((item) => item.active)?.href ?? items[0]?.href ?? "";
  const visualHref =
    pending && pending.from === pathname && items.some((item) => item.href === pending.to)
      ? pending.to
      : currentHref;

  const navRef = useRef<HTMLElement>(null);
  const tabRefs = useRef<Record<string, HTMLAnchorElement | null>>({});
  const barRef = useRef<HTMLSpanElement>(null);
  const visualRef = useRef(visualHref);
  const measured = useRef(false);

  useLayoutEffect(() => {
    visualRef.current = visualHref;
    const ok = placeIndicator(
      navRef.current,
      tabRefs.current[visualHref],
      barRef.current,
      variant,
      measured.current,
    );
    if (ok) measured.current = true;
  }, [visualHref, variant, items]);

  useEffect(() => {
    const nav = navRef.current;
    if (!nav || typeof ResizeObserver === "undefined") return;
    let initial = true;
    const observer = new ResizeObserver(() => {
      if (initial) {
        initial = false;
        return;
      }
      placeIndicator(nav, tabRefs.current[visualRef.current], barRef.current, variant, false);
    });
    observer.observe(nav);
    return () => observer.disconnect();
  }, [variant]);

  const underline = variant === "underline";
  return (
    <nav
      ref={navRef}
      aria-label={ariaLabel}
      className={cx(
        "group/tabs relative flex",
        underline ? "flex-wrap gap-1 border-b border-border" : "gap-1",
        className,
      )}
    >
      <span
        ref={barRef}
        aria-hidden="true"
        className={cx(
          "pointer-events-none absolute top-0 left-0 opacity-0 motion-reduce:transition-none",
          underline
            ? "h-0.5 bg-primary transition-[transform,width] duration-200 ease-out"
            : cx(
                "rounded-control transition-[transform,width,height] duration-200 ease-out",
                pillClassName,
              ),
        )}
      />
      {items.map((item) => {
        const active = visualHref === item.href;
        return (
          <Link
            key={item.href}
            ref={(node) => {
              tabRefs.current[item.href] = node;
            }}
            href={item.href}
            aria-current={item.active ? "page" : undefined}
            onClick={(event) => {
              if (item.href !== currentHref && isPlainLeftClick(event)) {
                setPending({ from: pathname, to: item.href });
              }
            }}
            className={cx(
              "relative z-10 text-sm font-medium transition-colors duration-150 motion-reduce:transition-none",
              underline
                ? cx(
                    "-mb-px border-b-2 border-transparent px-3 py-2",
                    active
                      ? "text-foreground group-not-data-[measured]/tabs:border-primary"
                      : "text-muted hover:text-foreground",
                  )
                : cx(
                    "flex items-center justify-between gap-2 rounded-control px-3 py-1.5",
                    active ? "text-foreground" : "text-muted hover:text-foreground",
                  ),
            )}
          >
            {!underline && active ? (
              <span
                aria-hidden="true"
                className={cx(
                  "pointer-events-none absolute inset-0 -z-10 rounded-control group-data-[measured]/tabs:hidden",
                  pillClassName,
                )}
              />
            ) : null}
            <span>{item.label}</span>
            {item.trailing}
          </Link>
        );
      })}
    </nav>
  );
}
