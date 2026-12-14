"use client";

import { useInfiniteQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useMembers } from "@/features/members";
import { ArgumentList } from "@/features/tool-arguments";
import {
  type AppResponse,
  type AuditAction,
  type AuditActor,
  type AuditEventResponse,
  listAuditEvents,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Badge,
  type BadgeTone,
  Button,
  Field,
  FieldControl,
  FormError,
  ListCard,
  PageHeader,
  Panel,
  SelectField,
  TableSkeleton,
} from "@/shared/ui";

import { type AuditFilters, dayEnd, dayStart, exportHref } from "./audit-filters";

const PAGE = 50;
const ALL = "all";
const ACTORS: readonly AuditActor[] = ["account", "end_user", "model", "system"];
const ACTIONS = [
  "tool_call.allowed",
  "tool_call.refused",
  "tool_call.succeeded",
  "tool_call.failed",
  "tool_call.outcome_unknown",
  "tool_call.tested",
  "approval.requested",
  "approval.approved",
  "approval.rejected",
  "approval.expired",
  "approval.cancelled",
  "config.tool_attached",
  "config.tool_detached",
  "config.tool_policy_changed",
  "config.mcp_tools_approved",
] as const satisfies readonly AuditAction[];

const TONES: Partial<Record<AuditAction, BadgeTone>> = {
  "tool_call.succeeded": "success",
  "approval.approved": "success",
  "tool_call.failed": "danger",
  "tool_call.refused": "danger",
  "approval.rejected": "danger",
  "tool_call.outcome_unknown": "warning",
  "approval.expired": "warning",
};

/** Locale keys cannot hold the dots of an action. */
function actionKey(action: AuditAction) {
  return action.replace(".", "_") as "tool_call_allowed";
}

function useAuditEvents(filters: AuditFilters) {
  return useInfiniteQuery({
    queryKey: ["auditEvents", filters],
    queryFn: async ({ pageParam, signal }) => {
      const query = { ...filters, before: pageParam, limit: PAGE };
      return (await listAuditEvents({ query, signal, throwOnError: true })).data;
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => (page.length === PAGE ? page.at(-1)?.id : undefined),
  });
}

/** Every tool call, approval, and change of a tool's configuration. Nothing here can be edited. */
export function AuditLogPage({ apps }: { apps: AppResponse[] }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [filters, setFilters] = useState<AuditFilters>({});
  const events = useAuditEvents(filters);
  const rows = events.data?.pages.flat();
  return (
    <>
      <PageHeader
        title={t("audit.title")}
        description={t("audit.description")}
        actions={
          <a
            href={exportHref(filters)}
            download
            className="inline-flex h-9 items-center rounded-control border border-border bg-surface px-4 text-sm font-medium hover:bg-background"
          >
            {t("audit.export")}
          </a>
        }
      />
      <Panel title={t("audit.filters")}>
        <Filters
          apps={apps}
          onChange={(change) => setFilters((current) => ({ ...current, ...change }))}
        />
      </Panel>
      <Panel title={t("audit.events")}>
        <FormError>{events.isError ? errorText(events.error) : null}</FormError>
        {!rows && !events.isError ? (
          <ListCard className="px-4">
            <TableSkeleton columns={4} label={t("common.loading")} />
          </ListCard>
        ) : null}
        {rows?.length === 0 ? <p className="text-sm text-muted">{t("audit.empty")}</p> : null}
        {rows?.length ? (
          <ListCard>
            <ul className="divide-y divide-border">
              {rows.map((event) => (
                <EventRow key={event.id} event={event} apps={apps} />
              ))}
            </ul>
          </ListCard>
        ) : null}
        {events.hasNextPage ? (
          <Button
            variant="secondary"
            className="self-center"
            disabled={events.isFetchingNextPage}
            onClick={() => void events.fetchNextPage()}
          >
            {t("audit.more")}
          </Button>
        ) : null}
      </Panel>
    </>
  );
}

function Filters({
  apps,
  onChange,
}: {
  apps: AppResponse[];
  onChange: (change: AuditFilters) => void;
}) {
  const { t } = useTranslation();
  const all = { value: ALL, label: t("audit.all") };
  const chosen = (value: string) => (value === ALL ? undefined : value);
  return (
    <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
      <SelectField
        label={t("audit.app")}
        defaultValue={ALL}
        onValueChange={(value) => onChange({ app_id: chosen(value) })}
        options={[all, ...apps.map((app) => ({ value: app.id, label: app.name }))]}
      />
      <SelectField
        label={t("audit.action")}
        defaultValue={ALL}
        onValueChange={(value) => onChange({ action: chosen(value) as AuditAction | undefined })}
        options={[
          all,
          ...ACTIONS.map((value) => ({ value, label: t(`audit.actions.${actionKey(value)}`) })),
        ]}
      />
      <SelectField
        label={t("audit.actor")}
        defaultValue={ALL}
        onValueChange={(value) => onChange({ actor: chosen(value) as AuditActor | undefined })}
        options={[all, ...ACTORS.map((value) => ({ value, label: t(`audit.actors.${value}`) }))]}
      />
      <Field label={t("audit.tool")} description={t("audit.toolHint")}>
        <FieldControl
          onBlur={(event) => onChange({ tool: event.currentTarget.value.trim() || undefined })}
          onKeyDown={(event) => {
            if (event.key === "Enter") {
              onChange({ tool: event.currentTarget.value.trim() || undefined });
            }
          }}
        />
      </Field>
      <Field label={t("audit.from")}>
        <FieldControl
          type="date"
          onChange={(event) => onChange({ since: dayStart(event.target.value) })}
        />
      </Field>
      <Field label={t("audit.to")}>
        <FieldControl
          type="date"
          onChange={(event) => onChange({ until: dayEnd(event.target.value) })}
        />
      </Field>
    </div>
  );
}

function EventRow({ event, apps }: { event: AuditEventResponse; apps: AppResponse[] }) {
  const { t } = useTranslation();
  const format = useFormat();
  const members = useMembers();
  const member = members.data?.find((candidate) => candidate.account_id === event.actor_id);
  const app = apps.find((candidate) => candidate.id === event.app_id);
  return (
    <li className="px-4">
      <details>
        <summary className="flex cursor-pointer flex-wrap items-center gap-x-4 gap-y-1 py-3 text-sm">
          <time dateTime={event.created_at} className="w-44 shrink-0 text-muted tabular-nums">
            {format.dateTime(event.created_at)}
          </time>
          <Badge tone={TONES[event.action]}>{t(`audit.actions.${actionKey(event.action)}`)}</Badge>
          <code className="min-w-0 truncate text-xs">{event.tool}</code>
          <span className="ml-auto text-muted">
            {member?.name ?? t(`audit.actors.${event.actor}`)}
            {app ? ` · ${app.name}` : ""}
          </span>
        </summary>
        <div className="mb-3 flex flex-col gap-3 rounded-control border border-border bg-background p-3 text-sm">
          {event.error_code ? (
            <p>
              <span className="text-muted">{t("audit.errorCode")}</span>{" "}
              <code>{event.error_code}</code>
            </p>
          ) : null}
          {event.arguments ? (
            <section aria-label={t("audit.arguments")}>
              <h3 className="mb-1 text-xs font-medium">{t("audit.arguments")}</h3>
              <ArgumentList values={event.arguments} />
            </section>
          ) : null}
          {Object.keys(event.details).length ? (
            <section aria-label={t("audit.details")}>
              <h3 className="mb-1 text-xs font-medium">{t("audit.details")}</h3>
              <ArgumentList values={event.details} />
            </section>
          ) : null}
        </div>
      </details>
    </li>
  );
}
