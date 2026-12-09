"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useEffect } from "react";
import { useTranslation } from "react-i18next";

import {
  getAppReadinessOptions,
  getAppReadinessQueryKey,
  type ReadinessCheckResponse,
  type ReadinessResponse,
  useApiErrorText,
} from "@/shared/api";
import { cx, FormError, Panel, PanelSkeleton } from "@/shared/ui";

type Status = ReadinessCheckResponse["status"];
type Group = "model" | "roles" | "knowledge" | "tools" | "deployments";

const GROUP_OF: Record<string, Group> = {
  model_missing: "model",
  role_prompt_unpublished: "roles",
  knowledge_no_reader: "knowledge",
  knowledge_not_indexed: "knowledge",
  tool_unavailable: "tools",
  tool_blocked_for_all_roles: "tools",
  tool_changed: "tools",
  tool_nested_approval: "tools",
  many_tools: "tools",
  deployment_role_unready: "deployments",
  widget_no_entry: "deployments",
  no_deployment: "deployments",
  console_replaced: "deployments",
};
const GROUPS: readonly Group[] = ["model", "roles", "knowledge", "tools", "deployments"];
const STATUS_MARK: Record<Status, string> = { done: "✓", missing: "○", blocked: "✕", warning: "!" };
const STATUS_TONE: Record<Status, string> = {
  done: "text-success",
  missing: "text-muted",
  blocked: "text-danger",
  warning: "text-warning",
};

export function useAppReadiness(appId: string) {
  return useQuery(getAppReadinessOptions({ path: { app_id: appId } }));
}

/** Any change to the app (roles, prompts, knowledge, deployments) can change its readiness. */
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

/** "Ready" or "N to fix", shown in the app header and the app list. */
export function ReadinessBadge({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const readiness = useAppReadiness(appId);
  if (!readiness.data) return null;
  const count = toFix(readiness.data);
  return (
    <Link
      href={`/apps/${appId}`}
      className={cx(
        "inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium whitespace-nowrap",
        count === 0 ? "border-success text-success" : "border-danger text-danger",
      )}
    >
      {count === 0 ? t("readiness.ready") : t("readiness.toFix", { count })}
    </Link>
  );
}

/** Every check of the app, grouped, each failing one with a button to where it is fixed. */
export function ReadinessPanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const readiness = useAppReadiness(appId);

  if (readiness.isError) return <FormError>{errorText(readiness.error)}</FormError>;
  if (!readiness.data) return <PanelSkeleton lines={5} />;
  const count = toFix(readiness.data);
  return (
    <Panel
      title={t("readiness.title")}
      description={count === 0 ? t("readiness.readyHint") : t("readiness.notReadyHint", { count })}
    >
      <div className="flex flex-col gap-5">
        {GROUPS.map((group) => {
          const checks = readiness.data.checks.filter((check) => GROUP_OF[check.code] === group);
          if (checks.length === 0) return null;
          return (
            <section key={group} className="flex flex-col gap-2">
              <h3 className="text-sm font-semibold">{t(`readiness.groups.${group}`)}</h3>
              <ul className="flex flex-col gap-1.5">
                {checks.map((check) => (
                  <CheckRow key={`${check.code}-${check.subject.id}`} check={check} />
                ))}
              </ul>
            </section>
          );
        })}
      </div>
    </Panel>
  );
}

function CheckRow({ check }: { check: ReadinessCheckResponse }) {
  const { t, i18n } = useTranslation();
  const key = `readiness.checks.${check.code}.${check.status === "done" ? "done" : "failing"}`;
  const text = i18n.exists(key)
    ? t(key as "readiness.ready", { name: check.subject.name })
    : check.code;
  return (
    <li className="flex items-start gap-3 text-sm">
      <span
        aria-hidden="true"
        className={cx("w-4 shrink-0 text-center font-semibold", STATUS_TONE[check.status])}
      >
        {STATUS_MARK[check.status]}
      </span>
      <span className="flex-1">
        <span className="sr-only">{t(`readiness.status.${check.status}`)}: </span>
        {text}
      </span>
      {check.status !== "done" ? (
        <Link
          href={check.fix}
          className="shrink-0 text-xs font-medium text-primary hover:underline"
        >
          {t("readiness.fix")}
        </Link>
      ) : null}
    </li>
  );
}
