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
  Badge,
  type BadgeTone,
  Button,
  CheckboxField,
  cx,
  FormError,
  Panel,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import { definitionDiff, type DiffLine } from "./definition-diff";
import { McpServerActions, McpStatusBadge } from "./mcp-servers";
import { useApproveMcpTools, useMcpServer } from "./tool-queries";
import { ToolArgumentsTable, ToolHints } from "./tool-row";
import { TryToolButton } from "./try-tool";
import { UsedBy } from "./used-by";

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

function ReviewPanel({ server }: { server: McpServerResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const approve = useApproveMcpTools();
  const tools = server.tools.filter((tool) => tool.status !== "removed");
  const gone = server.tools.filter((tool) => tool.status === "removed");
  const [chosen, setChosen] = useState(
    () => new Set(tools.filter((tool) => tool.status === "approved").map((tool) => tool.name)),
  );

  function toggle(name: string, checked: boolean) {
    const next = new Set(chosen);
    if (checked) next.add(name);
    else next.delete(name);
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
        <ul className="flex flex-col">
          {tools.map((tool) => (
            <McpToolRow
              key={tool.name}
              tool={tool}
              toolName={`${server.identifier}__${tool.name}`}
              checked={chosen.has(tool.name)}
              onChange={(checked) => toggle(tool.name, checked)}
            />
          ))}
        </ul>
      )}
      {gone.length ? (
        <p className="text-sm text-muted">
          {t("tools.mcp.removed", { names: gone.map((tool) => tool.name).join(", ") })}
        </p>
      ) : null}
      <FormError>{approve.isError ? errorText(approve.error) : null}</FormError>
      {tools.length ? (
        <div className="flex justify-end gap-2">
          <Button
            variant="secondary"
            onClick={() => setChosen(new Set(tools.map((tool) => tool.name)))}
          >
            {t("tools.mcp.selectAll")}
          </Button>
          <Button disabled={approve.isPending} onClick={save}>
            {t("tools.mcp.approveSelected", { count: chosen.size })}
          </Button>
        </div>
      ) : null}
    </Panel>
  );
}

const TONES: Record<McpToolStatus, BadgeTone> = {
  approved: "success",
  pending: "warning",
  changed: "danger",
  disabled: "neutral",
  removed: "neutral",
};

function McpToolRow({
  tool,
  toolName,
  checked,
  onChange,
}: {
  tool: McpToolResponse;
  toolName: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}) {
  const { t } = useTranslation();
  const description = String(tool.definition.description ?? "");
  const parameters = (tool.definition.inputSchema ?? {}) as { [key: string]: unknown };
  const triable = { name: toolName, description, parameters, source: "mcp", hints: tool.hints };
  const changed = tool.status === "changed" && tool.approved_definition;
  return (
    <li className="flex flex-col gap-2 border-t border-border py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <CheckboxField
          label={<span className="font-medium">{tool.name}</span>}
          checked={checked}
          onCheckedChange={(value) => onChange(value === true)}
        />
        <Badge tone={TONES[tool.status]}>{t(`tools.mcp.toolStatus.${tool.status}`)}</Badge>
        <ToolHints hints={tool.hints} />
        {tool.status === "approved" ? (
          <span className="ml-auto">
            <TryToolButton tool={{ ...triable, source: "mcp" }} />
          </span>
        ) : null}
      </div>
      {changed && tool.approved_definition ? (
        <DefinitionChange before={tool.approved_definition} after={tool.definition} />
      ) : (
        <p className="text-sm whitespace-pre-wrap text-muted">{description}</p>
      )}
      <ToolArgumentsTable parameters={parameters} />
    </li>
  );
}

function DefinitionChange({
  before,
  after,
}: {
  before: { [key: string]: unknown };
  after: { [key: string]: unknown };
}) {
  const { t } = useTranslation();
  const diff = definitionDiff(before, after);
  return (
    <div className="grid gap-3 md:grid-cols-2">
      <DiffColumn title={t("tools.mcp.approvedVersion")} lines={diff.before} tone="bg-danger/10" />
      <DiffColumn title={t("tools.mcp.newVersion")} lines={diff.after} tone="bg-success/10" />
    </div>
  );
}

function DiffColumn({ title, lines, tone }: { title: string; lines: DiffLine[]; tone: string }) {
  const { t } = useTranslation();
  return (
    <div className="min-w-0 rounded-control border border-border p-3">
      <h3 className="mb-2 text-xs font-medium text-muted">{title}</h3>
      <div className="flex flex-col text-xs break-words whitespace-pre-wrap">
        {lines.map((line, index) => (
          // Two lines may read the same; their place tells them apart and never changes.
          <span key={index} className={cx("px-1", line.changed && tone)}>
            {line.changed ? <span className="sr-only">{t("tools.mcp.changedLine")} </span> : null}
            {line.text}
          </span>
        ))}
      </div>
    </div>
  );
}
