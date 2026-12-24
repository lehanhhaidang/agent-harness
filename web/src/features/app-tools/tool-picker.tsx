"use client";

import Link from "next/link";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { AvailableToolResponse, ToolSource } from "@/shared/api";
import { Button, CheckboxField, cx, FormError, Input } from "@/shared/ui";

import { isBulkSelectable, ToolPickerCard } from "./tool-picker-card";

const SOURCES: readonly ToolSource[] = ["native", "mcp", "openapi", "http", "app", "workflow"];

type SourceFilter = "all" | ToolSource;

export type ToolPickerProps = {
  tools: AvailableToolResponse[];
  selected: ReadonlySet<string>;
  pending: boolean;
  error: string | null;
  onSelectedChange: (next: Set<string>) => void;
  onConfigure: (tool: AvailableToolResponse) => void;
  onAttachMany: (tools: AvailableToolResponse[]) => void;
};

/** Filterable 2-column card grid for picking one or more tools to attach to an agent. */
export function ToolPicker({
  tools,
  selected,
  pending,
  error,
  onSelectedChange,
  onConfigure,
  onAttachMany,
}: ToolPickerProps) {
  const { t } = useTranslation();
  const [search, setSearch] = useState("");
  const [source, setSource] = useState<SourceFilter>("all");
  const [hideAttached, setHideAttached] = useState(false);

  const query = search.trim().toLowerCase();
  const matching = tools.filter((tool) => {
    if (hideAttached && tool.attached) return false;
    return `${tool.tool} ${tool.description}`.toLowerCase().includes(query);
  });
  const visible = source === "all" ? matching : matching.filter((tool) => tool.source === source);
  const selectableVisible = visible.filter(isBulkSelectable);
  const selectedTools = tools.filter((tool) => isBulkSelectable(tool) && selected.has(tool.tool));

  function toggle(name: string, checked: boolean) {
    const next = new Set(selected);
    if (checked) next.add(name);
    else next.delete(name);
    onSelectedChange(next);
  }

  function selectShown() {
    const next = new Set(selected);
    for (const tool of selectableVisible) next.add(tool.tool);
    onSelectedChange(next);
  }

  return (
    <div className="flex flex-col gap-3">
      <PickerToolbar
        tools={tools}
        matching={matching}
        selectableVisible={selectableVisible}
        selected={selected}
        search={search}
        source={source}
        hideAttached={hideAttached}
        onSearch={setSearch}
        onSource={setSource}
        onHideAttached={setHideAttached}
        onSelectShown={selectShown}
        onClear={() => onSelectedChange(new Set())}
      />
      <div className="flex max-h-[55dvh] flex-col gap-4 overflow-y-auto">
        {visible.length === 0 ? (
          <p className="py-4 text-sm text-muted">{t("appTools.noneFound")}</p>
        ) : (
          <PickerGrid
            visible={visible}
            source={source}
            selected={selected}
            onToggle={toggle}
            onConfigure={onConfigure}
          />
        )}
      </div>
      <FormError>{error}</FormError>
      <PickerFooter
        selectedTools={selectedTools}
        pending={pending}
        onConfigure={onConfigure}
        onAttachMany={onAttachMany}
      />
    </div>
  );
}

type ToolbarProps = {
  tools: AvailableToolResponse[];
  matching: AvailableToolResponse[];
  selectableVisible: AvailableToolResponse[];
  selected: ReadonlySet<string>;
  search: string;
  source: SourceFilter;
  hideAttached: boolean;
  onSearch: (value: string) => void;
  onSource: (value: SourceFilter) => void;
  onHideAttached: (value: boolean) => void;
  onSelectShown: () => void;
  onClear: () => void;
};

function PickerToolbar(props: ToolbarProps) {
  const { t } = useTranslation();
  const presentSources = SOURCES.filter((item) => props.tools.some((tool) => tool.source === item));
  const visibleSelected = props.selectableVisible.filter((tool) => props.selected.has(tool.tool));
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-3">
        <Input
          type="search"
          autoFocus
          aria-label={t("appTools.search")}
          placeholder={t("appTools.search")}
          value={props.search}
          onChange={(event) => props.onSearch(event.target.value)}
          className="min-w-48 flex-1"
        />
        <CheckboxField
          label={t("appTools.hideAttached")}
          checked={props.hideAttached}
          onCheckedChange={(value) => props.onHideAttached(value === true)}
        />
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <div className="flex flex-wrap items-center gap-1" role="group">
          <FilterPill
            active={props.source === "all"}
            onClick={() => props.onSource("all")}
            label={`${t("appTools.allSources")} (${props.matching.length})`}
          />
          {presentSources.map((item) => (
            <FilterPill
              key={item}
              active={props.source === item}
              onClick={() => props.onSource(item)}
              label={`${t(`tools.sources.${item}`)} (${props.matching.filter((tool) => tool.source === item).length})`}
            />
          ))}
        </div>
        <div className="ml-auto flex items-center gap-1.5">
          <Button
            variant="secondary"
            className="h-7 px-2.5 text-xs"
            disabled={
              props.selectableVisible.length === 0 ||
              visibleSelected.length === props.selectableVisible.length
            }
            onClick={props.onSelectShown}
          >
            {t("appTools.selectShown")}
          </Button>
          <Button
            variant="ghost"
            className="h-7 px-2.5 text-xs"
            disabled={props.selected.size === 0}
            onClick={props.onClear}
          >
            {t("appTools.clearSelection")}
          </Button>
        </div>
      </div>
    </div>
  );
}

function FilterPill({
  active,
  label,
  onClick,
}: {
  active: boolean;
  label: string;
  onClick: () => void;
}) {
  return (
    <button
      type="button"
      aria-pressed={active}
      onClick={onClick}
      className={cx(
        "cursor-pointer rounded-control border px-2.5 py-1 text-xs font-medium transition-colors",
        active
          ? "border-primary/40 bg-primary/10 text-primary"
          : "border-border bg-surface text-muted hover:text-foreground",
      )}
    >
      {label}
    </button>
  );
}

function PickerGrid({
  visible,
  source,
  selected,
  onToggle,
  onConfigure,
}: {
  visible: AvailableToolResponse[];
  source: SourceFilter;
  selected: ReadonlySet<string>;
  onToggle: (name: string, checked: boolean) => void;
  onConfigure: (tool: AvailableToolResponse) => void;
}) {
  const { t } = useTranslation();
  const renderCards = (items: AvailableToolResponse[]) => (
    <div className="grid gap-2.5 sm:grid-cols-2">
      {items.map((tool) => (
        <ToolPickerCard
          key={tool.tool}
          tool={tool}
          checked={selected.has(tool.tool)}
          onToggle={(checked) => onToggle(tool.tool, checked)}
          onConfigure={() => onConfigure(tool)}
        />
      ))}
    </div>
  );
  if (source !== "all") return renderCards(visible);
  return (
    <>
      {SOURCES.map((groupSource) => {
        const group = visible.filter((tool) => tool.source === groupSource);
        return group.length ? (
          <section key={groupSource} className="flex flex-col gap-2">
            <h3 className="text-xs font-medium text-muted">
              {t(`tools.sources.${groupSource}`)} ({group.length})
            </h3>
            {renderCards(group)}
          </section>
        ) : null;
      })}
    </>
  );
}

function PickerFooter({
  selectedTools,
  pending,
  onConfigure,
  onAttachMany,
}: {
  selectedTools: AvailableToolResponse[];
  pending: boolean;
  onConfigure: (tool: AvailableToolResponse) => void;
  onAttachMany: (tools: AvailableToolResponse[]) => void;
}) {
  const { t } = useTranslation();
  const count = selectedTools.length;
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-t border-border pt-3">
      <div className="text-xs text-muted">
        {count > 0 ? (
          <span className="font-medium text-foreground">
            {t("appTools.selectedCount", { count })}
          </span>
        ) : (
          <>
            {t("appTools.pickerHint")}{" "}
            <Link href="/tools" className="text-primary hover:underline">
              {t("appTools.openTools")}
            </Link>
          </>
        )}
      </div>
      <div className="flex items-center gap-2">
        {count === 1 ? (
          <Button
            variant="secondary"
            disabled={pending}
            onClick={() => onConfigure(selectedTools[0]!)}
          >
            {t("appTools.configure")}
          </Button>
        ) : null}
        <Button disabled={pending || count === 0} onClick={() => onAttachMany(selectedTools)}>
          {count > 0 ? t("appTools.attachSelected", { count }) : t("appTools.attach")}
        </Button>
      </div>
    </div>
  );
}
