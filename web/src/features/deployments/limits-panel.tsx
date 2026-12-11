"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, type RateLimitFields, useApiErrorText } from "@/shared/api";
import { Button, FormError, Input, Panel, PanelSkeleton } from "@/shared/ui";

import { useRateLimits, useSetRateLimits } from "./deployment-queries";

const FIELDS = [
  "messages_per_end_user_per_minute",
  "messages_per_deployment_per_minute",
  "max_active_runs",
  "session_starts_per_ip_per_minute",
  "messages_per_api_key_per_minute",
] as const;
type LimitField = (typeof FIELDS)[number];

function fieldsFor(deployment: DeploymentResponse): readonly LimitField[] {
  return FIELDS.filter(
    (field) =>
      (field !== "session_starts_per_ip_per_minute" ||
        deployment.kind === "widget" ||
        deployment.kind === "standalone") &&
      (field !== "messages_per_api_key_per_minute" || deployment.kind === "api"),
  );
}

/** The deployment's rate limits with their effective values and operator ceilings (spec P2-05, P2-06, P2-08). */
export function LimitsPanel({ deployment }: { deployment: DeploymentResponse }) {
  const limits = useRateLimits(deployment.id);
  if (!limits.data) return <PanelSkeleton lines={4} />;
  return (
    <LimitsForm
      deployment={deployment}
      saved={limits.data.values}
      effective={limits.data.effective}
      ceilings={limits.data.ceilings}
    />
  );
}

function LimitsForm({
  deployment,
  saved,
  effective,
  ceilings,
}: {
  deployment: DeploymentResponse;
  saved: RateLimitFields;
  effective: Record<LimitField, number>;
  ceilings: Record<LimitField, number>;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const save = useSetRateLimits();
  const [draft, setDraft] = useState<Record<LimitField, string>>(
    () =>
      Object.fromEntries(
        FIELDS.map((field) => [field, saved[field] == null ? "" : String(saved[field])]),
      ) as Record<LimitField, string>,
  );
  const visible = fieldsFor(deployment);
  return (
    <Panel title={t("deployments.sections.limits")} description={t("deployments.limitsHint")}>
      <div className="grid gap-4 sm:grid-cols-2">
        {visible.map((field) => (
          <label key={field} className="flex flex-col gap-1.5 text-sm font-medium">
            {t(`deployments.limits.${field}`)}
            <Input
              type="number"
              min={0}
              max={ceilings[field] || 100000}
              inputMode="numeric"
              placeholder={t("deployments.defaultPlaceholder")}
              value={draft[field]}
              onChange={(event) => setDraft({ ...draft, [field]: event.target.value })}
            />
            <span className="text-xs font-normal text-muted">
              {effective[field] === 0
                ? t("deployments.unlimited")
                : t("deployments.effective", { value: effective[field] })}
              {ceilings[field] ? ` · ${t("deployments.ceiling", { value: ceilings[field] })}` : ""}
            </span>
          </label>
        ))}
      </div>
      <div>
        <Button
          disabled={save.isPending}
          onClick={() =>
            save.mutate({
              path: { deployment_id: deployment.id },
              body: Object.fromEntries(
                FIELDS.map((field) => [field, draft[field] === "" ? null : Number(draft[field])]),
              ) as RateLimitFields,
            })
          }
        >
          {t("common.save")}
        </Button>
      </div>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
    </Panel>
  );
}
