"use client";

import { Star, Search, X } from "lucide-react";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import type { WorkflowResponse } from "@/shared/api";
import { cx } from "@/shared/ui";
import type { NodeKind } from "./graph";
import { ICONS } from "./node-card";

export const STEP_MIME = "application/x-workflow-step";
type Catalog = WorkflowResponse["catalog"];

export function matchingNodes(catalog: Catalog, query: string, label: (kind: NodeKind) => string) {
  const words = query.toLowerCase().trim().split(/\s+/);
  const latest = new Map<NodeKind, Catalog[number]>();
  for (const def of catalog) {
    if (def.type === "start" || (latest.get(def.type)?.version ?? 0) >= def.version) continue;
    latest.set(def.type, def);
  }
  return Array.from(latest.values()).filter((def) => {
    const search = [label(def.type), def.type, def.group, ...def.aliases].join(" ").toLowerCase();
    return words.every((word) => search.includes(word));
  });
}

export function NodePicker({
  catalog,
  onPick,
  close,
  recent,
  favorites,
  toggle,
}: {
  catalog: Catalog;
  onPick: (kind: NodeKind) => void;
  close: () => void;
  recent: NodeKind[];
  favorites: NodeKind[];
  toggle: (kind: NodeKind) => void;
}) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const [index, setIndex] = useState(0);
  const label = (kind: NodeKind) => t(`workflows.nodes.${kind}`);
  const group = (def: Catalog[number]) =>
    favorites.includes(def.type)
      ? t("workflows.editor.favorites")
      : recent.includes(def.type)
        ? t("workflows.editor.recent")
        : t("workflows.groups." + def.group, { defaultValue: def.group });
  const rank = (def: Catalog[number]) =>
    favorites.includes(def.type) ? -2 : recent.includes(def.type) ? -1 : 0;
  const results = matchingNodes(catalog, query, label).sort(
    (a, b) =>
      rank(a) - rank(b) ||
      group(a).localeCompare(group(b)) ||
      recent.indexOf(a.type) - recent.indexOf(b.type),
  );
  return (
    <nav
      aria-label={t("workflows.palette")}
      className="absolute inset-y-0 left-0 z-20 flex w-64 max-w-full flex-col gap-2 border-r border-border bg-surface p-3 shadow-lg"
    >
      <div className="flex items-center gap-2 rounded-control border border-border p-2 focus-within:border-primary">
        <Search size={14} />
        <input
          ref={focusSearch}
          className="min-w-0 flex-1 text-sm outline-none"
          value={query}
          aria-label={t("workflows.editor.search")}
          placeholder={t("workflows.editor.search")}
          onChange={(event) => {
            setQuery(event.target.value);
            setIndex(0);
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.stopPropagation();
              close();
              return;
            }
            if (!results.length) return;
            if (event.key === "Enter") {
              const item = results[index];
              if (item) onPick(item.type);
            }
            if (event.key === "ArrowUp" || event.key === "ArrowDown") {
              event.preventDefault();
              const next =
                (index + (event.key === "ArrowUp" ? -1 : 1) + results.length) % results.length;
              setIndex(next);
              document.getElementById("pick-" + next)?.scrollIntoView({ block: "nearest" });
            }
          }}
        />
        <button type="button" aria-label={t("workflows.editor.close")} onClick={close}>
          <X size={16} />
        </button>
      </div>
      <div className="overflow-y-auto">
        {results.map((def, i) => {
          const Icon = ICONS[def.type];
          return (
            <div key={def.type}>
              {!i || group(results[i - 1]!) !== group(def) ? (
                <h3 className="px-2 pt-3 pb-1 text-xs font-semibold text-muted">{group(def)}</h3>
              ) : null}
              <div
                id={"pick-" + i}
                className={cx(
                  "flex items-center rounded-control px-2 hover:bg-foreground/5",
                  index === i && "bg-primary/10 text-primary",
                )}
              >
                <button
                  type="button"
                  className="flex flex-1 cursor-grab items-center gap-2 py-2 text-left text-sm"
                  draggable
                  onDragStart={(event) => event.dataTransfer.setData(STEP_MIME, def.type)}
                  onClick={() => onPick(def.type)}
                >
                  <Icon size={16} />
                  {label(def.type)}
                </button>
                <button
                  type="button"
                  aria-pressed={favorites.includes(def.type)}
                  aria-label={t("workflows.editor.favorites") + " " + label(def.type)}
                  onClick={() => toggle(def.type)}
                >
                  <Star size={14} fill={favorites.includes(def.type) ? "currentColor" : "none"} />
                </button>
              </div>
            </div>
          );
        })}
      </div>
    </nav>
  );
}
function focusSearch(input: HTMLInputElement | null) {
  input?.focus();
}
