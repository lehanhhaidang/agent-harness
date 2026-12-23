"use client";

import { Server } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";

import { type McpServerResponse, type McpServerStatus, useApiErrorText } from "@/shared/api";
import {
  Badge,
  Button,
  CardGrid,
  FormError,
  GRID_PANEL_CLASS,
  Panel,
  SkeletonLines,
  type BadgeTone,
} from "@/shared/ui";

import { AddMcpAppDialog } from "./mcp-app-dialog";
import { AddMcpServerDialog, EditMcpServerDialog } from "./mcp-server-dialog";
import {
  toReview,
  useDeleteMcpServer,
  useMcpServers,
  useMcpSignIn,
  useRefreshMcpServer,
} from "./tool-queries";
import { DeleteToolSource, UsedBy } from "./used-by";

const TONES: Record<McpServerStatus, BadgeTone> = {
  active: "success",
  pending_review: "warning",
  needs_auth: "warning",
  unreachable: "danger",
};

export function McpStatusBadge({ status }: { status: McpServerStatus }) {
  const { t } = useTranslation();
  return <Badge tone={TONES[status]}>{t(`tools.mcp.status.${status}`)}</Badge>;
}

export function McpServersPage() {
  const { t, i18n } = useTranslation();
  const errorText = useApiErrorText();
  const servers = useMcpServers();
  const signInError = useSearchParams().get("sign_in_error");
  const key = `errors.${signInError}`;
  return (
    <Panel
      title={t("tools.tabs.mcp")}
      description={t("tools.mcp.description")}
      actions={
        <span className="flex flex-wrap gap-2">
          <AddMcpAppDialog />
          <AddMcpServerDialog />
        </span>
      }
    >
      <FormError>
        {signInError
          ? t(i18n.exists(key) ? (key as "errors.unknown") : "errors.oauth_failed")
          : null}
      </FormError>
      <FormError>{servers.isError ? errorText(servers.error) : null}</FormError>
      {!servers.data && !servers.isError ? <SkeletonLines label={t("common.loading")} /> : null}
      {servers.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("tools.mcp.empty")}</p>
      ) : null}
      {servers.data?.length ? (
        <CardGrid>
          {servers.data.map((server) => (
            <ServerCard key={server.id} server={server} />
          ))}
        </CardGrid>
      ) : null}
    </Panel>
  );
}

function ServerCard({ server }: { server: McpServerResponse }) {
  const { t } = useTranslation();
  const waiting = toReview(server);
  return (
    <div className={GRID_PANEL_CLASS}>
      <div className="flex items-start justify-between gap-3">
        <span className="flex size-9 shrink-0 items-center justify-center rounded-control bg-foreground/6 text-foreground">
          <Server size={18} aria-hidden="true" />
        </span>
        <span className="flex flex-wrap justify-end gap-1.5">
          <McpStatusBadge status={server.status} />
          {waiting ? (
            <Badge tone="warning">{t("tools.mcp.toReview", { count: waiting })}</Badge>
          ) : null}
        </span>
      </div>
      <div className="flex min-w-0 flex-col gap-1">
        <Link
          href={`/tools/mcp/${server.id}`}
          className="truncate text-sm font-medium text-foreground transition-colors hover:text-primary"
        >
          {server.name}
        </Link>
        <span className="line-clamp-2 text-xs break-all text-muted">{server.url}</span>
        <UsedBy source="mcp" id={server.id} />
      </div>
      <div className="mt-auto">
        <McpServerActions server={server} review />
      </div>
    </div>
  );
}

export function McpServerActions({
  server,
  review = false,
  onDeleted,
}: {
  server: McpServerResponse;
  /** Show the link to the review page. */
  review?: boolean;
  onDeleted?: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const refresh = useRefreshMcpServer();
  const signIn = useMcpSignIn();
  const remove = useDeleteMcpServer();
  const path = { server_id: server.id };
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap items-center gap-2">
        {review ? (
          <Link
            href={`/tools/mcp/${server.id}`}
            className="inline-flex h-9 items-center rounded-control border border-border bg-surface px-3.5 text-sm font-medium text-foreground transition-colors hover:border-muted/50 hover:bg-foreground/5"
          >
            {t("tools.mcp.review")}
          </Link>
        ) : null}
        {server.auth === "oauth" && server.grant === "authorization_code" ? (
          <Button
            variant={server.status === "needs_auth" ? "primary" : "secondary"}
            disabled={signIn.isPending}
            onClick={() => signIn.mutate({ path })}
          >
            {t(server.status === "needs_auth" ? "tools.mcp.signIn" : "tools.mcp.signInAgain")}
          </Button>
        ) : null}
        {server.status !== "needs_auth" ? (
          <Button
            variant="secondary"
            disabled={refresh.isPending}
            onClick={() => refresh.mutate({ path })}
          >
            {t(refresh.isPending ? "tools.mcp.refreshing" : "tools.mcp.refresh")}
          </Button>
        ) : null}
        <EditMcpServerDialog server={server} />
        <DeleteToolSource
          source="mcp"
          id={server.id}
          name={server.name}
          remove={remove}
          onDelete={() => remove.mutate({ path }, { onSuccess: onDeleted })}
        />
      </div>
      <FormError>{refresh.isError ? errorText(refresh.error) : null}</FormError>
      <FormError>{signIn.isError ? errorText(signIn.error) : null}</FormError>
    </div>
  );
}
