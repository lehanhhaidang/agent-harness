"use client";

import { useTranslation } from "react-i18next";

import type { RetrievedSource } from "@/shared/api";

type DocumentSources = { key: string; name: string; sources: RetrievedSource[] };

/** Sources grouped by document, in the order the answer first used them. */
function byDocument(sources: RetrievedSource[]): DocumentSources[] {
  const groups = new Map<string, DocumentSources>();
  for (const source of sources) {
    const key = source.document_id ?? `${source.knowledge_base_id}:${source.document_name}`;
    const group = groups.get(key) ?? { key, name: source.document_name, sources: [] };
    group.sources.push(source);
    groups.set(key, group);
  }
  return [...groups.values()];
}

/**
 * The documents an answer drew on (sources: an established platform's chat citations: grouped
 * by document, shown once the answer is complete, scores left out for end users). Each
 * document opens to its excerpts, numbered as they were given to the model.
 */
export function MessageSources({ sources }: { sources: RetrievedSource[] }) {
  const { t } = useTranslation();
  if (!sources.length) return null;
  return (
    <div className="flex max-w-[85%] flex-col gap-1 text-xs">
      <span className="text-muted">{t("widget.sources")}</span>
      {byDocument(sources).map((doc) => (
        <details key={doc.key} className="rounded-control border border-border bg-surface">
          <summary className="cursor-pointer px-2 py-1">
            {doc.name || t("widget.untitledSource")}
            <span className="text-muted">
              {" "}
              · {t("widget.excerpts", { count: doc.sources.length })}
            </span>
          </summary>
          <ol className="flex flex-col gap-2 border-t border-border px-2 py-2">
            {doc.sources.map((source) => (
              <li key={source.position}>
                <span className="text-muted">
                  [{source.position}]
                  {source.page ? ` ${t("widget.page", { page: source.page })}` : ""}
                </span>
                <p className="whitespace-pre-wrap">{source.excerpt}</p>
              </li>
            ))}
          </ol>
        </details>
      ))}
    </div>
  );
}
