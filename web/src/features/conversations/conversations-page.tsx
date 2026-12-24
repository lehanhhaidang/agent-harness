"use client";

import { useInfiniteQuery, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { dayEnd, dayStart } from "@/features/audit";
import {
  type ConversationRowResponse,
  listAppConversations,
  listAppDeploymentsOptions,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
  Button,
  CheckboxField,
  cx,
  Field,
  FieldControl,
  FormError,
  ListCard,
  PageHeader,
  SelectField,
  TableSkeleton,
} from "@/shared/ui";

import { ConversationDetail } from "./conversation-detail";
import { userName } from "./user-name";

const PAGE = 50;
const ALL = "all";
const MAX_SEARCH = 200;

type Filters = {
  deployment_id?: string;
  since?: string;
  until?: string;
  search?: string;
  failed?: boolean;
};

function useConversations(appId: string, filters: Filters) {
  return useInfiniteQuery({
    queryKey: ["appConversations", appId, filters],
    queryFn: async ({ pageParam, signal }) => {
      const query = { ...filters, before: pageParam, limit: PAGE };
      return (
        await listAppConversations({ path: { app_id: appId }, query, signal, throwOnError: true })
      ).data;
    },
    initialPageParam: undefined as string | undefined,
    getNextPageParam: (page) => (page.length === PAGE ? page.at(-1)?.id : undefined),
    staleTime: 0,
  });
}

/** A conversation that moves to the top between two pages is in both; the first one is the newer. */
function uniqueRows(pages: ConversationRowResponse[][]): ConversationRowResponse[] {
  return [
    ...new Map(
      pages
        .flat()
        .toReversed()
        .map((row) => [row.id, row]),
    ).values(),
  ].toReversed();
}

/** What people asked the agent, to read only (spec AC-03). */
export function ConversationsPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const chosen = useSearchParams().get("conversation");
  const [filters, setFilters] = useState<Filters>({});
  const list = useConversations(appId, filters);
  const rows = list.data ? uniqueRows(list.data.pages) : undefined;
  const queries = useQueryClient();
  const refresh = () => {
    void list.refetch();
    void queries.invalidateQueries({ queryKey: [{ _id: "getAppConversation" }] });
  };
  const filtered = Object.values(filters).some(Boolean);
  return (
    <>
      <PageHeader
        title={t("conversations.title")}
        description={t("conversations.description")}
        actions={
          <Button variant="secondary" disabled={list.isFetching} onClick={refresh}>
            <RefreshCw size={14} aria-hidden="true" />
            {t("conversations.refresh")}
          </Button>
        }
      />
      <FilterBar
        appId={appId}
        hidden={Boolean(chosen)}
        onChange={(change) => setFilters((current) => ({ ...current, ...change }))}
      />
      <div className={cx("grid items-start gap-6", chosen && "lg:grid-cols-[19rem_minmax(0,1fr)]")}>
        <section
          aria-label={t("conversations.list")}
          className={cx("min-w-0 flex-col gap-4", chosen ? "hidden lg:flex" : "flex")}
        >
          <FormError>{list.isError ? errorText(list.error) : null}</FormError>
          {!rows && !list.isError ? (
            <ListCard className="px-4">
              <TableSkeleton columns={3} label={t("common.loading")} />
            </ListCard>
          ) : null}
          {rows?.length === 0 ? (
            <p className="text-sm text-muted">
              {t(filtered ? "conversations.noMatch" : "conversations.empty")}
            </p>
          ) : null}
          {rows?.length ? (
            <ListCard>
              <ul className="divide-y divide-border">
                {rows.map((row) => (
                  <Row key={row.id} appId={appId} row={row} active={row.id === chosen} />
                ))}
              </ul>
            </ListCard>
          ) : null}
          {list.hasNextPage ? (
            <Button
              variant="secondary"
              className="self-center"
              disabled={list.isFetchingNextPage}
              onClick={() => void list.fetchNextPage()}
            >
              {t("conversations.more")}
            </Button>
          ) : null}
        </section>
        {chosen ? <ConversationDetail key={chosen} appId={appId} conversationId={chosen} /> : null}
      </div>
    </>
  );
}

function FilterBar({
  appId,
  hidden,
  onChange,
}: {
  appId: string;
  /** On a narrow screen an open conversation takes the whole page. */
  hidden: boolean;
  onChange: (change: Filters) => void;
}) {
  const { t } = useTranslation();
  const deployments = useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
  const search = (value: string) => onChange({ search: value.trim() || undefined });
  return (
    <div className={cx("flex-col gap-4", hidden ? "hidden lg:flex" : "flex")}>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Field label={t("conversations.search")}>
          <FieldControl
            type="search"
            maxLength={MAX_SEARCH}
            placeholder={t("conversations.searchHint")}
            onBlur={(event) => search(event.currentTarget.value)}
            onKeyDown={(event) => {
              if (event.key === "Enter") search(event.currentTarget.value);
            }}
          />
        </Field>
        <SelectField
          label={t("conversations.deployment")}
          defaultValue={ALL}
          onValueChange={(value) => onChange({ deployment_id: value === ALL ? undefined : value })}
          options={[
            { value: ALL, label: t("conversations.all") },
            ...(deployments.data ?? []).map(({ id, name }) => ({ value: id, label: name })),
          ]}
        />
        <Field label={t("conversations.from")}>
          <FieldControl
            type="date"
            onChange={(event) => onChange({ since: dayStart(event.target.value) })}
          />
        </Field>
        <Field label={t("conversations.to")}>
          <FieldControl
            type="date"
            onChange={(event) => onChange({ until: dayEnd(event.target.value) })}
          />
        </Field>
      </div>
      <CheckboxField
        label={t("conversations.onlyFailed")}
        onCheckedChange={(on) => onChange({ failed: on || undefined })}
      />
    </div>
  );
}

function Row({
  appId,
  row,
  active,
}: {
  appId: string;
  row: ConversationRowResponse;
  active: boolean;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <li>
      <Link
        href={ROUTES.agentConversations(appId, row.id)}
        scroll={false}
        aria-current={active || undefined}
        className={cx(
          "flex flex-col gap-1 px-4 py-3 text-sm",
          active ? "bg-primary/8" : "hover:bg-foreground/4",
        )}
      >
        <span className="flex items-center justify-between gap-3">
          <span className="min-w-0 truncate font-medium">
            {row.title || t("conversations.untitled")}
          </span>
          {row.failed_count ? (
            <Badge tone="danger">{t("conversations.failed", { count: row.failed_count })}</Badge>
          ) : null}
        </span>
        <span className="truncate text-xs text-muted">
          {userName(row.user, (id) => t("conversations.visitor", { id }))} · {row.deployment.name}
        </span>
        <span className="text-xs text-muted tabular-nums">
          <time dateTime={row.updated_at}>{format.dateTime(row.updated_at)}</time> ·{" "}
          {t("conversations.messages", { count: row.message_count })}
        </span>
      </Link>
    </li>
  );
}
