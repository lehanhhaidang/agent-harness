"use client";

import { Star, Search, X, Boxes } from "lucide-react";
import { useCallback, useMemo, useRef, useState } from "react";
import { useTranslation } from "react-i18next";
import type { WorkflowResponse } from "@/shared/api";
import { cx } from "@/shared/ui";
import type { NodeKind } from "./graph";
import { ICONS } from "./node-card";
import { matchingPresets, type NodePreset } from "./presets";
import { type TriggerKind, TRIGGERS } from "./triggers";

export const STEP_MIME = "application/x-workflow-step";
type Catalog = WorkflowResponse["catalog"];

function aliases(kind: NodeKind) {
  if (kind === "send") return ["Telegram", "Discord"];
  if (kind === "reply") return ["Telegram", "Chat"];
  if (kind === "http_request") return ["GraphQL"];
  if (kind === "edit_fields") return ["Rename Keys"];
  return [];
}
export function matchingNodes(catalog: Catalog, query: string, label: (kind: NodeKind) => string) {
  const words = query.toLowerCase().trim().split(/\s+/);
  const latest = new Map<NodeKind, Catalog[number]>();
  for (const def of catalog) {
    if (def.type === "start" || (latest.get(def.type)?.version ?? 0) >= def.version) continue;
    latest.set(def.type, def);
  }
  return Array.from(latest.values()).filter((def) => {
    const search = [label(def.type), def.type, def.group, ...def.aliases, ...aliases(def.type)]
      .join(" ")
      .toLowerCase();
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
  onTrigger,
  onPreset,
}: {
  catalog: Catalog;
  onPick: (kind: NodeKind) => void;
  close: () => void;
  recent: NodeKind[];
  favorites: NodeKind[];
  toggle: (kind: NodeKind) => void;
  /** Offers the ways to start; only while the workflow has no trigger yet. */
  onTrigger?: (kind: TriggerKind) => void;
  onPreset?: (preset: NodePreset) => void;
}) {
  const { t } = useTranslation();
  const [query, setQuery] = useState("");
  const scroll = useRef<HTMLDivElement>(null);
  const [offset, setOffset] = useState(0);
  const [index, setIndex] = useState(0);
  const label = useCallback((kind: NodeKind) => t(`workflows.nodes.${kind}`), [t]);
  const group = useCallback(
    (def: Catalog[number]) =>
      favorites.includes(def.type)
        ? t("workflows.editor.favorites")
        : recent.includes(def.type)
          ? t("workflows.editor.recent")
          : t("workflows.groups." + def.group, { defaultValue: def.group }),
    [favorites, recent, t],
  );
  const results = useMemo(() => {
    const rank = (def: Catalog[number]) =>
      favorites.includes(def.type) ? -2 : recent.includes(def.type) ? -1 : 0;
    const needle = query.trim().toLowerCase();
    function score(def: Catalog[number]) {
      if (!needle) return 0;
      const terms = [def.type, label(def.type), ...def.aliases, ...aliases(def.type)].map((term) =>
        term.toLowerCase(),
      );
      if (terms.includes(needle)) return 0;
      return terms.some((term) => term.startsWith(needle)) ? 1 : 2;
    }
    return matchingNodes(catalog, query, label)
      .map((def) => ({
        def,
        score: score(def),
        rank: rank(def),
        group: group(def),
        recent: recent.indexOf(def.type),
      }))
      .sort(
        (a, b) =>
          a.score - b.score ||
          a.rank - b.rank ||
          a.group.localeCompare(b.group) ||
          a.recent - b.recent,
      )
      .map((item) => item.def);
  }, [catalog, query, label, group, favorites, recent]);
  const words = query.toLowerCase().trim().split(/\s+/);
  const triggers = TRIGGERS.filter(({ kind }) => {
    const text = `${t(`workflows.starts.${kind}`)} ${kind}`.toLowerCase();
    return onTrigger && words.every((word) => text.includes(word));
  });
  const presets = onPreset
    ? matchingPresets(query, (id) => t(`workflows.presets.items.${id}.title`))
    : [];
  const windowed = results.length > 60;
  const start = windowed ? Math.max(0, Math.floor(offset / 44) - 5) : 0;
  const visible = windowed ? results.slice(start, start + 40) : results;
  return (
    <nav
      aria-label={t("workflows.palette")}
      className="absolute inset-y-0 left-0 z-20 flex w-80 max-w-full flex-col gap-2 border-r border-border bg-surface p-3 shadow-lg"
    >
      <div className="flex items-center justify-between px-1 pt-1">
        <strong className="text-sm">{t("workflows.editor.add")}</strong>
        <span className="text-xs tabular-nums text-muted">{results.length}</span>
      </div>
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
            setOffset(0);
            if (scroll.current) scroll.current.scrollTop = 0;
          }}
          onKeyDown={(event) => {
            if (event.key === "Escape") {
              event.stopPropagation();
              close();
              return;
            }
            if (event.key === "Enter" && !results.length) {
              if (triggers[0]) onTrigger?.(triggers[0].kind);
              else if (presets[0]) onPreset?.(presets[0]);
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
              if (windowed && scroll.current) {
                const box = scroll.current;
                if (next * 44 < box.scrollTop || next * 44 + 44 > box.scrollTop + box.clientHeight)
                  box.scrollTop = next * 44;
                setOffset(box.scrollTop);
              } else
                document.getElementById("pick-" + next)?.scrollIntoView?.({ block: "nearest" });
            }
          }}
        />
        <button type="button" aria-label={t("workflows.editor.close")} onClick={close}>
          <X size={16} />
        </button>
      </div>
      <div
        ref={scroll}
        className="overflow-y-auto"
        onScroll={(event) => {
          if (windowed) setOffset(event.currentTarget.scrollTop);
        }}
      >
        {triggers.length ? (
          <section aria-label={t("workflows.starts.title")}>
            <h3 className="px-2 pt-3 pb-1 text-xs font-semibold text-muted">
              {t("workflows.starts.title")}
            </h3>
            {triggers.map(({ kind, icon: Icon }) => (
              <button
                key={kind}
                type="button"
                className="flex w-full cursor-pointer items-center gap-2 rounded-control px-2 py-2 text-left text-sm hover:bg-foreground/5"
                onClick={() => onTrigger?.(kind)}
              >
                <span className="wf-node" data-kind="start" data-group="flow">
                  <span className="wf-node-icon block rounded-control bg-foreground/5 p-1.5">
                    <Icon size={18} aria-hidden="true" />
                  </span>
                </span>
                <span className="min-w-0">
                  <span className="block truncate">{t(`workflows.starts.${kind}`)}</span>
                  <span className="line-clamp-2 text-xs text-muted">
                    {t(`workflows.starts.about.${kind}`)}
                  </span>
                </span>
              </button>
            ))}
          </section>
        ) : null}
        {!results.length && !triggers.length && !presets.length ? (
          <p role="status" className="px-2 py-6 text-sm text-muted">
            {t("workflows.editor.none")}
          </p>
        ) : null}
        <div
          style={
            windowed
              ? {
                  paddingTop: start * 44,
                  paddingBottom: Math.max(0, results.length - start - visible.length) * 44,
                }
              : undefined
          }
        >
          {visible.map((def, position) => {
            const i = position + start;
            const Icon = ICONS[def.type] ?? Boxes;
            return (
              <div key={def.type} className={windowed ? "h-11" : undefined}>
                {!windowed && (!i || group(results[i - 1]!) !== group(def)) ? (
                  <h3 className="px-2 pt-3 pb-1 text-xs font-semibold text-muted">{group(def)}</h3>
                ) : null}
                <div
                  id={"pick-" + i}
                  className={cx(
                    "group flex items-center rounded-control px-2 hover:bg-foreground/5",
                    index === i && "bg-primary/10",
                  )}
                >
                  <button
                    type="button"
                    className="flex min-w-0 flex-1 cursor-grab items-center gap-2 py-2 text-left text-sm"
                    draggable
                    onDragStart={(event) => event.dataTransfer.setData(STEP_MIME, def.type)}
                    onClick={() => onPick(def.type)}
                  >
                    <span className="wf-node" data-kind={def.type} data-group={def.group}>
                      <span className="wf-node-icon block rounded-control bg-foreground/5 p-1.5">
                        <Icon size={18} aria-hidden="true" />
                      </span>
                    </span>
                    <span className="min-w-0">
                      <span className="block truncate">{label(def.type)}</span>
                      {windowed ? null : (
                        <span className="line-clamp-2 text-xs text-muted">
                          {t(`workflows.canvas.about.${def.type}`, { defaultValue: "" })}
                        </span>
                      )}
                    </span>
                  </button>
                  <button
                    type="button"
                    className="cursor-pointer rounded-control p-1 text-muted hover:text-foreground focus-visible:opacity-100 aria-pressed:text-warning aria-pressed:opacity-100 group-hover:opacity-100 pointer-fine:opacity-0"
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
        {presets.length ? (
          <section aria-label={t("workflows.presets.title")}>
            <h3 className="px-2 pt-3 pb-1 text-xs font-semibold text-muted">
              {t("workflows.presets.title")}
            </h3>
            {presets.map((preset) => (
              <button
                key={preset.id}
                type="button"
                className="flex w-full cursor-pointer items-center gap-2 rounded-control px-2 py-2 text-left text-sm hover:bg-foreground/5"
                onClick={() => onPreset?.(preset)}
              >
                <span className="wf-node" data-kind="http_request" data-group="resources">
                  <span className="wf-node-icon block rounded-control bg-foreground/5 p-1.5">
                    <preset.icon size={18} aria-hidden="true" />
                  </span>
                </span>
                <span className="min-w-0">
                  <span className="block truncate">
                    {t(`workflows.presets.items.${preset.id}.title`)}
                  </span>
                  <span className="text-xs text-muted">
                    {t(`workflows.presets.items.${preset.id}.about`)}
                  </span>
                </span>
              </button>
            ))}
          </section>
        ) : null}
      </div>
    </nav>
  );
}
function focusSearch(input: HTMLInputElement | null) {
  input?.focus();
}
