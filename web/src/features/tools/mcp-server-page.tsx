"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type McpServerResponse,
  type McpToolResponse,
  type McpToolStatus,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  CardGrid,
  cx,
  FormError,
  Input,
  Panel,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import { McpServerActions, McpStatusBadge } from "./mcp-servers";
import { McpToolCard } from "./mcp-tool-card";
import { useApproveMcpTools, useMcpServer } from "./tool-queries";
import { UsedBy } from "./used-by";

type ReviewFilter = "all" | "needsReview" | "approved";

const STATUS_ORDER: Record<McpToolStatus, number> = {
  changed: 0,
  pending: 1,
  approved: 2,
  disabled: 3,
  removed: 4,
};

function needsReview(status: McpToolStatus): boolean {
  return status === "pending" || status === "changed";
}

function matchesFilter(tool: McpToolResponse, filter: ReviewFilter, query: string): boolean {
  if (filter === "needsReview" && !needsReview(tool.status)) return false;
  if (filter === "approved" && tool.status !== "approved") return false;
  if (!query) return true;
  const text = `${tool.name} ${String(tool.definition.description ?? "")}`.toLowerCase();
  return text.includes(query);
}

/** One server and the review of its tools: nothing it offers is used before an admin approved it. */
export function McpServerPage({ serverId }: { serverId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const signedIn = useSearchParams().get("signed_in") !== null;
  const server = useMcpServer(serverId);
  if (server.isError) return <FormError>{errorText(server.error)}</FormError>;
  if (!server.data) return <PanelSkeleton label={t("common.loading")} />;
  // Remount the review when the list of tools changed, so the checkboxes start from what is stored.
  const version = server.data.tools.map((tool) => tool.status + tool.definition_hash).join();
  return (
    <>
      <Link href="/tools/mcp" className="text-sm text-primary hover:underline">
        ← {t("tools.mcp.back")}
      </Link>
      {signedIn ? (
        <p role="status" className="text-sm text-success">
          {t("tools.mcp.signedIn")}
        </p>
      ) : null}
      <Panel
        title={server.data.name}
        description={server.data.url}
        actions={
          <>
            <UsedBy source="mcp" id={server.data.id} />
            <McpStatusBadge status={server.data.status} />
          </>
        }
      >
        <McpServerActions server={server.data} onDeleted={() => router.push("/tools/mcp")} />
      </Panel>
      <ReviewPanel key={version} server={server.data} />
    </>
  );
}

export function ReviewPanel({ server }: { server: McpServerResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const approve = useApproveMcpTools();
  const tools = server.tools
    .filter((tool) => tool.status !== "removed")
    .toSorted((a, b) => STATUS_ORDER[a.status] - STATUS_ORDER[b.status]);
  const gone = server.tools.filter((tool) => tool.status === "removed");
  const [chosen, setChosen] = useState(
    () => new Set(tools.filter((tool) => tool.status === "approved").map((tool) => tool.name)),
  );
  const [search, setSearch] = useState("");
  const [filter, setFilter] = useState<ReviewFilter>("all");

  const query = search.trim().toLowerCase();
  const visible = tools.filter((tool) => matchesFilter(tool, filter, query));

  function toggle(name: string, checked: boolean) {
    const next = new Set(chosen);
    if (checked) next.add(name);
    else next.delete(name);
    setChosen(next);
  }

  function selectVisible(add: boolean) {
    const next = new Set(chosen);
    for (const tool of visible) {
      if (add) next.add(tool.name);
      else next.delete(tool.name);
    }
    setChosen(next);
  }

  function save() {
    const approved = tools.filter((tool) => chosen.has(tool.name));
    approve.mutate(
      {
        path: { server_id: server.id },
        body: {
          tools: approved.map(({ name, definition_hash }) => ({ name, definition_hash })),
        },
      },
      { onSuccess: () => toast.add({ title: t("tools.mcp.saved", { count: approved.length }) }) },
    );
  }

  return (
    <Panel title={t("tools.mcp.reviewTitle")} description={t("tools.mcp.reviewDescription")}>
      {tools.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.mcp.noTools")}</p>
      ) : (
        <>
          <ReviewToolbar
            tools={tools}
            visible={visible}
            chosen={chosen}
            search={search}
            filter={filter}
            onSearch={setSearch}
            onFilter={setFilter}
            onSelectAll={() => selectVisible(true)}
            onClear={() => selectVisible(false)}
          />
          {visible.length === 0 ? (
            <p className="text-sm text-muted">{t("tools.mcp.noneFound")}</p>
          ) : (
            <CardGrid>
              {visible.map((tool) => (
                <McpToolCard
                  key={tool.name}
                  tool={tool}
                  toolName={`${server.identifier}__${tool.name}`}
                  checked={chosen.has(tool.name)}
                  onChange={(checked) => toggle(tool.name, checked)}
                />
              ))}
            </CardGrid>
          )}
        </>
      )}
      {gone.length ? (
        <p className="text-sm text-muted">
          {t("tools.mcp.removed", { names: gone.map((tool) => tool.name).join(", ") })}
        </p>
      ) : null}
      <FormError>{approve.isError ? errorText(approve.error) : null}</FormError>
      {tools.length ? (
        <div className="sticky bottom-4 z-20 flex flex-wrap items-center justify-end gap-2 rounded-panel border border-border bg-surface/95 px-4 py-3 shadow-md backdrop-blur-xs">
          <Button disabled={approve.isPending} onClick={save}>
            {t("tools.mcp.approveSelected", { count: chosen.size })}
          </Button>
        </div>
      ) : null}
    </Panel>
  );
}

function ReviewToolbar({
  tools,
  visible,
  chosen,
  search,
  filter,
  onSearch,
  onFilter,
  onSelectAll,
  onClear,
}: {
  tools: McpToolResponse[];
  visible: McpToolResponse[];
  chosen: ReadonlySet<string>;
  search: string;
  filter: ReviewFilter;
  onSearch: (value: string) => void;
  onFilter: (value: ReviewFilter) => void;
  onSelectAll: () => void;
  onClear: () => void;
}) {
  const { t } = useTranslation();
  const counts: Record<ReviewFilter, number> = {
    all: tools.length,
    needsReview: tools.filter((tool) => needsReview(tool.status)).length,
    approved: tools.filter((tool) => tool.status === "approved").length,
  };
  const visibleChosen = visible.filter((tool) => chosen.has(tool.name)).length;
  return (
    <div className="flex flex-wrap items-center gap-2">
      <Input
        type="search"
        aria-label={t("tools.mcp.search")}
        placeholder={t("tools.mcp.search")}
        value={search}
        onChange={(event) => onSearch(event.target.value)}
        className="sm:max-w-xs"
      />
      <div className="flex flex-wrap items-center gap-1" role="group">
        {(["all", "needsReview", "approved"] as const).map((key) =>
          key === "all" || counts[key] > 0 ? (
            <button
              key={key}
              type="button"
              aria-pressed={filter === key}
              onClick={() => onFilter(key)}
              className={cx(
                "cursor-pointer rounded-control border px-2.5 py-1 text-xs font-medium transition-colors",
                filter === key
                  ? "border-primary/40 bg-primary/10 text-primary"
                  : "border-border bg-surface text-muted hover:text-foreground",
              )}
            >
              {t(`tools.mcp.filters.${key}`)} ({counts[key]})
            </button>
          ) : null,
        )}
      </div>
      <div className="ml-auto flex items-center gap-1.5">
        <Button
          variant="secondary"
          className="h-8 px-2.5 text-xs"
          disabled={visible.length === 0 || visibleChosen === visible.length}
          onClick={onSelectAll}
        >
          {t("tools.mcp.selectAll")}
        </Button>
        <Button
          variant="ghost"
          className="h-8 px-2.5 text-xs"
          disabled={visibleChosen === 0}
          onClick={onClear}
        >
          {t("tools.mcp.clearSelection")}
        </Button>
      </div>
    </div>
  );
}
