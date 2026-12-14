"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useTranslation } from "react-i18next";

import { type McpServerResponse, type McpServerStatus, useApiErrorText } from "@/shared/api";
import { Badge, type BadgeTone, Button, FormError, Panel, SkeletonLines } from "@/shared/ui";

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
      actions={<AddMcpServerDialog />}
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
      <ul className="flex flex-col">
        {servers.data?.map((server) => (
          <ServerRow key={server.id} server={server} />
        ))}
      </ul>
    </Panel>
  );
}

function ServerRow({ server }: { server: McpServerResponse }) {
  const { t } = useTranslation();
  const waiting = toReview(server);
  return (
    <li className="flex flex-col gap-2 border-t border-border py-3 first:border-t-0 first:pt-0">
      <div className="flex flex-wrap items-center gap-2">
        <Link
          href={`/tools/mcp/${server.id}`}
          className="font-medium text-foreground transition-colors hover:text-primary"
        >
          {server.name}
        </Link>
        <McpStatusBadge status={server.status} />
        {waiting ? (
          <Badge tone="warning">{t("tools.mcp.toReview", { count: waiting })}</Badge>
        ) : null}
        <UsedBy source="mcp" id={server.id} />
      </div>
      <p className="text-xs break-all text-muted">{server.url}</p>
      <McpServerActions server={server} review />
    </li>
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
