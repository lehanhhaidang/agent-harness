"use client";

import { Popover } from "@base-ui/react/popover";
import { ChevronRight, FileText } from "lucide-react";
import { useTranslation } from "react-i18next";

import type { RetrievedSource } from "@/shared/api";

import { byDocument } from "./citations";

/** The number after a statement. Hovering, focusing with a click, or tapping it shows the excerpt it stands for. */
export function CitationMark({ source }: { source: RetrievedSource }) {
  const { t } = useTranslation();
  const name = source.document_name || t("widget.untitledSource");
  return (
    <Popover.Root>
      <Popover.Trigger
        openOnHover
        delay={150}
        aria-label={t("widget.openSource", { number: source.position, name })}
        className="mx-0.5 inline-flex h-4 min-w-4 cursor-pointer items-center justify-center rounded-full bg-foreground/8 px-1 align-[0.15em] text-[10px] leading-none font-medium text-muted hover:bg-primary hover:text-primary-foreground focus-visible:outline-2 focus-visible:outline-primary data-popup-open:bg-primary data-popup-open:text-primary-foreground"
      >
        {source.position}
      </Popover.Trigger>
      <Popover.Portal>
        <Popover.Positioner side="top" sideOffset={6} collisionPadding={8} className="z-50">
          <Popover.Popup className="flex max-h-60 w-72 max-w-[calc(100vw-1.5rem)] flex-col gap-1.5 overflow-y-auto rounded-panel border border-border bg-surface p-3 text-xs shadow-lg outline-hidden">
            <Popover.Title className="font-semibold break-words">{name}</Popover.Title>
            {source.page ? (
              <span className="text-muted">{t("widget.page", { page: source.page })}</span>
            ) : null}
            <Popover.Description className="break-words whitespace-pre-wrap text-muted">
              {source.excerpt}
            </Popover.Description>
          </Popover.Popup>
        </Popover.Positioner>
      </Popover.Portal>
    </Popover.Root>
  );
}

/** The documents an answer cites, folded into one line until the reader wants them (spec P4-16). */
export function MessageSources({ sources }: { sources: RetrievedSource[] }) {
  const { t } = useTranslation();
  if (!sources.length) return null;
  const documents = byDocument(sources);
  return (
    <details className="group max-w-[85%] text-xs">
      <summary className="flex w-fit cursor-pointer list-none items-center gap-1 rounded-control text-muted hover:text-foreground focus-visible:outline-2 focus-visible:outline-primary [&::-webkit-details-marker]:hidden">
        <FileText size={12} aria-hidden="true" />
        {t("widget.sourceCount", { count: documents.length })}
        <ChevronRight
          size={12}
          aria-hidden="true"
          className="transition-transform group-open:rotate-90 motion-reduce:transition-none"
        />
      </summary>
      <ul className="mt-1.5 flex flex-col gap-2.5 border-l-2 border-border pl-2.5">
        {documents.map((doc) => (
          <li key={doc.key} className="flex flex-col gap-1">
            <span className="font-medium break-words">
              {doc.name || t("widget.untitledSource")}
            </span>
            {doc.sources.map((source) => (
              <p key={source.position} className="line-clamp-3 break-words text-muted">
                [{source.position}]
                {source.page ? ` ${t("widget.page", { page: source.page })} ·` : ""}{" "}
                {source.excerpt}
              </p>
            ))}
          </li>
        ))}
      </ul>
    </details>
  );
}
