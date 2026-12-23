"use client";

import Link from "next/link";
import { useDeferredValue, useState } from "react";
import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { type SystemWorkspaceResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  ConfirmButton,
  FormError,
  Input,
  ListCard,
  PageHeader,
  Pager,
  TableSkeleton,
} from "@/shared/ui";

import { useLockWorkspace, useSystemWorkspaces, WORKSPACES_PER_PAGE } from "./system-queries";

/** Every workspace on this server: who owns it, how much it holds, and the lock. */
export function WorkspacesPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [search, setSearch] = useState("");
  const [offset, setOffset] = useState(0);
  const workspaces = useSystemWorkspaces(useDeferredValue(search), offset);

  return (
    <>
      <PageHeader
        title={t("system.workspaces.title")}
        description={t("system.workspaces.description")}
      />
      <Input
        type="search"
        aria-label={t("system.workspaces.search")}
        placeholder={t("system.workspaces.search")}
        value={search}
        onChange={(event) => {
          setSearch(event.target.value);
          setOffset(0);
        }}
      />
      <FormError>{workspaces.isError ? errorText(workspaces.error) : null}</FormError>
      {!workspaces.data && !workspaces.isError ? (
        <ListCard className="px-4">
          <TableSkeleton rows={3} columns={3} label={t("common.loading")} />
        </ListCard>
      ) : null}
      {workspaces.data ? (
        <>
          {workspaces.data.items.length === 0 ? (
            <p className="text-sm text-muted">{t("system.workspaces.none")}</p>
          ) : (
            <ListCard>
              <ul className="divide-y divide-border">
                {workspaces.data.items.map((workspace) => (
                  <WorkspaceRow key={workspace.id} workspace={workspace} />
                ))}
              </ul>
            </ListCard>
          )}
          <Pager
            offset={offset}
            total={workspaces.data.total}
            pageSize={WORKSPACES_PER_PAGE}
            onOffsetChange={setOffset}
          />
        </>
      ) : null}
    </>
  );
}

function WorkspaceRow({ workspace }: { workspace: SystemWorkspaceResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const admin = useCurrentAdmin();
  const lock = useLockWorkspace();
  const setLocked = (locked: boolean) =>
    lock.mutate({ path: { workspace_id: workspace.id }, body: { locked } });

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
      <div className="flex min-w-0 flex-1 basis-64 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <Link
            href={ROUTES.systemWorkspace(workspace.id)}
            className="truncate font-medium hover:underline"
          >
            {workspace.name}
          </Link>
          {workspace.locked ? (
            <span className="rounded bg-danger/10 px-2 py-0.5 text-xs text-danger">
              {t("system.workspaces.locked")}
            </span>
          ) : null}
        </div>
        <span className="truncate text-muted">
          {workspace.owner_name} · {workspace.owner_email}
        </span>
        <span className="text-xs text-muted">
          {t("system.workspaces.holds", {
            members: format.number(workspace.members),
            agents: format.number(workspace.agents),
            documents: format.number(workspace.documents),
            size: format.bytes(workspace.stored_bytes),
          })}
        </span>
        <span className="text-xs text-muted">
          {workspace.last_sign_in_at
            ? t("system.workspaces.lastSignIn", { at: format.dateTime(workspace.last_sign_in_at) })
            : t("system.workspaces.created", { at: format.dateTime(workspace.created_at) })}
        </span>
      </div>
      <Link
        href={ROUTES.systemWorkspace(workspace.id)}
        className="text-xs font-medium text-primary hover:underline"
      >
        {t("system.models.open")}
      </Link>
      {workspace.id === admin.workspace_id ? (
        <span className="text-xs text-muted">{t("system.workspaces.yours")}</span>
      ) : (
        <ConfirmButton
          variant={workspace.locked ? "secondary" : "danger"}
          title={t(`system.workspaces.${workspace.locked ? "unlockTitle" : "lockTitle"}`, {
            name: workspace.name,
          })}
          description={t(
            `system.workspaces.${workspace.locked ? "unlockDescription" : "lockDescription"}`,
          )}
          confirmLabel={t(`system.workspaces.${workspace.locked ? "unlock" : "lock"}`)}
          cancelLabel={t("common.cancel")}
          disabled={lock.isPending}
          onConfirm={() => setLocked(!workspace.locked)}
        >
          {t(`system.workspaces.${workspace.locked ? "unlock" : "lock"}`)}
        </ConfirmButton>
      )}
      <FormError>{lock.isError ? errorText(lock.error) : null}</FormError>
    </li>
  );
}
