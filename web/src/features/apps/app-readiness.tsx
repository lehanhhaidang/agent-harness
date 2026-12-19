"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, ArrowRight, CheckCircle2, Circle, XCircle } from "lucide-react";
import Link from "next/link";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import {
  getAppReadinessOptions,
  getAppReadinessQueryKey,
  type ReadinessCheckCode,
  type ReadinessCheckResponse,
  type ReadinessResponse,
  useApiErrorText,
} from "@/shared/api";
import { cx, FormError, ListCard, PageHeader, Skeleton } from "@/shared/ui";
import { ROUTES } from "@/shared/routes";

type Status = ReadinessCheckResponse["status"];
type Group = "model" | "prompt" | "knowledge" | "tools" | "deployments";

const GROUP_OF: Record<ReadinessCheckCode, Group> = {
  model_missing: "model",
  prompt_unpublished: "prompt",
  knowledge_not_indexed: "knowledge",
  agent_driven_without_knowledge_tool: "knowledge",
  tool_unavailable: "tools",
  tool_blocked: "tools",
  tool_changed: "tools",
  tool_nested_approval: "tools",
  many_tools: "tools",
  widget_no_entry: "deployments",
  no_deployment: "deployments",
  connection_broken: "deployments",
};
const GROUPS: readonly Group[] = ["model", "prompt", "knowledge", "tools", "deployments"];

const STATUS_PRIORITY: Record<Status, number> = {
  blocked: 3,
  missing: 2,
  warning: 1,
  done: 0,
};

const STATUS_STYLE: Record<Status, { icon: typeof CheckCircle2; tone: string }> = {
  done: { icon: CheckCircle2, tone: "text-success" },
  missing: { icon: Circle, tone: "text-muted" },
  blocked: { icon: XCircle, tone: "text-danger" },
  warning: { icon: AlertTriangle, tone: "text-warning" },
};

export function useAppReadiness(appId: string) {
  return useQuery(getAppReadinessOptions({ path: { app_id: appId } }));
}

/** Any change to the app (prompt, knowledge, tools, deployments) can change its readiness. */
export function useRefreshReadinessOnChange(appId: string) {
  const queryClient = useQueryClient();
  useEffect(
    () =>
      queryClient.getMutationCache().subscribe((event) => {
        if (event.type === "updated" && event.action.type === "success") {
          void queryClient.invalidateQueries({
            queryKey: getAppReadinessQueryKey({ path: { app_id: appId } }),
          });
        }
      }),
    [queryClient, appId],
  );
}

function toFix(readiness: ReadinessResponse): number {
  return readiness.checks.filter(
    (check) => check.status === "missing" || check.status === "blocked",
  ).length;
}

function worstStatus(checks: readonly ReadinessCheckResponse[]): Status {
  let worst: Status = "done";
  for (const check of checks) {
    if (STATUS_PRIORITY[check.status] > STATUS_PRIORITY[worst]) worst = check.status;
  }
  return worst;
}

/** "Ready" or "N to fix", shown in the app header and the app list. */
export function ReadinessBadge({ appId, linked = true }: { appId: string; linked?: boolean }) {
  const { t } = useTranslation();
  const readiness = useAppReadiness(appId);
  if (!readiness.data) return null;
  const count = toFix(readiness.data);
  const ready = count === 0;
  const className = cx(
    "inline-flex items-center gap-1.5 rounded-full px-2.5 py-0.5 text-xs font-medium whitespace-nowrap transition-colors",
    ready
      ? cx("bg-success/10 text-success", linked && "hover:bg-success/15")
      : cx("bg-danger/10 text-danger", linked && "hover:bg-danger/15"),
  );
  const content = (
    <>
      <span
        aria-hidden="true"
        className={cx("size-1.5 rounded-full", ready ? "bg-success" : "bg-danger")}
      />
      {ready ? t("readiness.ready") : t("readiness.toFix", { count })}
    </>
  );
  if (!linked) return <span className={className}>{content}</span>;
  return (
    <Link href={ROUTES.agent(appId)} className={className}>
      {content}
    </Link>
  );
}

/** Small status dot: green when ready, red when something blocks a chat. */
export function ReadinessDot({ appId }: { appId: string }) {
  const readiness = useAppReadiness(appId);
  const ready = readiness.data ? toFix(readiness.data) === 0 : null;
  return (
    <span
      aria-hidden="true"
      className={cx(
        "size-2 shrink-0 rounded-full",
        ready === null ? "bg-muted/40" : ready ? "bg-success" : "bg-danger",
      )}
    />
  );
}

/** One calm list: a row per area with its worst status; failing checks (with a fix link) first. */
export function ReadinessPanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const readiness = useAppReadiness(appId);

  if (readiness.isError) return <FormError>{errorText(readiness.error)}</FormError>;
  if (!readiness.data) return <ReadinessSkeleton label={t("common.loading")} />;

  const count = toFix(readiness.data);
  const grouped = GROUPS.map((group) => ({
    group,
    checks: readiness.data.checks.filter(
      (check) => (GROUP_OF[check.code] ?? "deployments") === group,
    ),
  })).filter((entry) => entry.checks.length > 0);

  return (
    <>
      <PageHeader
        title={t("readiness.title")}
        description={
          count === 0 ? t("readiness.readyHint") : t("readiness.notReadyHint", { count })
        }
      />
      <ListCard>
        {grouped.map(({ group, checks }) => {
          const status = worstStatus(checks);
          const { icon: Icon, tone } = STATUS_STYLE[status];
          const failing = checks.filter((check) => check.status !== "done");
          const passing = checks.filter((check) => check.status === "done");
          return (
            <section key={group} className="flex items-start gap-3 px-4 py-3.5">
              <Icon size={15} aria-hidden="true" className={cx("mt-0.5 shrink-0", tone)} />
              <div className="flex min-w-0 flex-1 flex-col gap-1.5">
                <h2 className="text-sm font-medium">
                  <span className="sr-only">{t(`readiness.status.${status}`)}: </span>
                  {t(`readiness.groups.${group}`)}
                </h2>
                {failing.length > 0 ? (
                  <ul className="flex flex-col gap-1">
                    {failing.map((check) => (
                      <CheckRow key={`${check.code}-${check.subject.id}`} check={check} />
                    ))}
                  </ul>
                ) : null}
                {passing.length > 0 ? (
                  <ul className="flex flex-wrap gap-x-1.5 text-xs leading-relaxed text-muted">
                    {passing.map((check, index) => (
                      <li key={`${check.code}-${check.subject.id}`}>
                        <span className="sr-only">{t("readiness.status.done")}: </span>
                        <CheckText check={check} />
                        {index < passing.length - 1 ? <span aria-hidden="true"> ·</span> : null}
                      </li>
                    ))}
                  </ul>
                ) : null}
              </div>
            </section>
          );
        })}
      </ListCard>
    </>
  );
}

function ReadinessSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-6 w-32" />
        <Skeleton className="h-4 w-72 max-w-full" />
      </div>
      <ListCard>
        {GROUPS.map((group, index) => (
          <div key={group} className="flex items-start gap-3 px-4 py-3.5">
            <Skeleton className="mt-0.5 size-4 shrink-0 rounded-full" />
            <div className="flex flex-1 flex-col gap-2">
              <Skeleton className={cx("h-4", index % 2 === 0 ? "w-20" : "w-28")} />
              <Skeleton className={cx("h-3", index % 2 === 0 ? "w-64" : "w-52")} />
            </div>
          </div>
        ))}
      </ListCard>
    </div>
  );
}

function CheckText({ check }: { check: ReadinessCheckResponse }) {
  const { t, i18n } = useTranslation();
  const key = `readiness.checks.${check.code}.${check.status === "done" ? "done" : "failing"}`;
  return i18n.exists(key) ? t(key as "readiness.ready", { name: check.subject.name }) : check.code;
}

function CheckRow({ check }: { check: ReadinessCheckResponse }) {
  const { t } = useTranslation();
  return (
    <li className="flex items-start justify-between gap-3 text-xs">
      <span className={cx("min-w-0 leading-relaxed", STATUS_STYLE[check.status].tone)}>
        <span className="sr-only">{t(`readiness.status.${check.status}`)}: </span>
        <CheckText check={check} />
      </span>
      <Link
        href={check.fix}
        className="group/fix inline-flex shrink-0 items-center gap-1 rounded-control px-2 py-0.5 font-medium text-primary transition-colors hover:bg-primary/10"
      >
        {t("readiness.fix")}
        <ArrowRight
          size={12}
          aria-hidden="true"
          className="transition-transform duration-150 group-hover/fix:translate-x-0.5 motion-reduce:transition-none"
        />
      </Link>
    </li>
  );
}
