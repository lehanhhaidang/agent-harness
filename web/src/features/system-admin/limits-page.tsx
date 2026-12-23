"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type QuotaDefaults,
  type RateCeilings,
  type SystemLimits,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formText,
  PageHeader,
  Panel,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import { useSaveSystemLimits, useSystemLimits } from "./system-queries";

type Range = readonly [min: number, max: number];

export const QUOTAS = {
  agents: [0, 1_000_000],
  knowledge_bases: [0, 1_000_000],
  documents: [0, 1_000_000],
  storage_mb: [0, 100_000_000],
  monthly_tokens: [0, 1_000_000_000_000_000],
} as const satisfies Record<keyof QuotaDefaults, Range>;

const RATES = {
  messages_per_end_user_per_minute: [0, 100_000],
  messages_per_deployment_per_minute: [0, 100_000],
  messages_per_api_key_per_minute: [0, 100_000],
  session_starts_per_ip_per_minute: [0, 100_000],
  max_active_runs: [0, 100_000],
} as const satisfies Record<keyof RateCeilings, Range>;

const OTHERS = {
  max_file_mb: [1, 100],
  deployments_per_agent: [1, 1000],
  api_keys_per_deployment: [1, 1000],
  channels_per_workspace: [1, 1000],
  mcp_servers_per_workspace: [0, 1000],
  http_credentials_per_workspace: [1, 1000],
  questions_per_set: [1, 10_000],
  evaluations_at_once: [1, 100],
  workflow_run_days: [1, 3650],
  blocking_timeout_seconds: [1, 140],
} as const satisfies Record<Exclude<keyof SystemLimits, "quotas" | "rates">, Range>;

function keys<T extends object>(ranges: T): (keyof T & string)[] {
  return Object.keys(ranges) as (keyof T & string)[];
}

/** The numbers of one group, as the form holds them. */
function numbers<T extends object>(form: FormData, ranges: T) {
  return Object.fromEntries(keys(ranges).map((name) => [name, Number(formText(form, name))]));
}

/** What every workspace may have at most, unless the system admin gave it values of its own. */
export function LimitsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const limits = useSystemLimits();

  return (
    <>
      <PageHeader title={t("system.limits.title")} description={t("system.limits.description")} />
      <FormError>{limits.isError ? errorText(limits.error) : null}</FormError>
      {!limits.data && !limits.isError ? <PanelSkeleton label={t("common.loading")} /> : null}
      {limits.data ? <LimitsForm limits={limits.data} /> : null}
    </>
  );
}

function LimitsForm({ limits }: { limits: SystemLimits }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveSystemLimits();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    save.mutate(
      {
        body: {
          ...numbers(form, OTHERS),
          quotas: numbers(form, QUOTAS),
          rates: numbers(form, RATES),
        },
      },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-6">
      <Panel title={t("system.limits.quotas")} description={t("system.limits.quotasHint")}>
        <div className="grid gap-4 sm:grid-cols-2">
          {keys(QUOTAS).map((name) => (
            <NumberField
              key={name}
              name={name}
              label={t(`system.limits.quota.${name}`)}
              range={QUOTAS[name]}
              value={limits.quotas?.[name]}
            />
          ))}
        </div>
      </Panel>
      <Panel title={t("system.limits.rates")} description={t("system.limits.ratesHint")}>
        <div className="grid gap-4 sm:grid-cols-2">
          {keys(RATES).map((name) => (
            <NumberField
              key={name}
              name={name}
              label={t(`system.limits.rate.${name}`)}
              range={RATES[name]}
              value={limits.rates?.[name]}
            />
          ))}
        </div>
      </Panel>
      <Panel title={t("system.limits.others")} description={t("system.limits.othersHint")}>
        <div className="grid gap-4 sm:grid-cols-2">
          {keys(OTHERS).map((name) => (
            <NumberField
              key={name}
              name={name}
              label={t(`system.limits.other.${name}`)}
              range={OTHERS[name]}
              value={limits[name]}
            />
          ))}
        </div>
      </Panel>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={save.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}

function NumberField({
  name,
  label,
  range: [min, max],
  value,
}: {
  name: string;
  label: string;
  range: Range;
  value: number | undefined;
}) {
  return (
    <Field label={label}>
      <FieldControl
        name={name}
        type="number"
        min={min}
        max={max}
        required
        defaultValue={value ?? min}
      />
    </Field>
  );
}
