"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { UsageList } from "@/features/settings";
import { type QuotaDefaults, useApiErrorText, type WorkspaceQuotasResponse } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Button,
  Field,
  FieldControl,
  FormError,
  formText,
  Panel,
  PanelSkeleton,
  useToast,
} from "@/shared/ui";

import { QUOTAS } from "./limits-page";
import { useSaveWorkspaceQuotas, useWorkspaceQuotas } from "./system-queries";

const NAMES = Object.keys(QUOTAS) as (keyof QuotaDefaults)[];

/** What one workspace holds, and limits of its own in place of the defaults. */
export function WorkspaceQuotasPanel({ workspaceId }: { workspaceId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const quotas = useWorkspaceQuotas(workspaceId);

  if (quotas.isError) return <FormError>{errorText(quotas.error)}</FormError>;
  if (!quotas.data) return <PanelSkeleton label={t("common.loading")} />;
  return (
    <Panel title={t("system.quotas.title")} description={t("system.quotas.description")}>
      <UsageList usage={quotas.data.usage} />
      <QuotasForm workspaceId={workspaceId} quotas={quotas.data} />
    </Panel>
  );
}

function QuotasForm({
  workspaceId,
  quotas,
}: {
  workspaceId: string;
  quotas: WorkspaceQuotasResponse;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveWorkspaceQuotas(workspaceId);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const body = Object.fromEntries(
      NAMES.map((name) => {
        const raw = formText(form, name).trim();
        return [name, raw === "" ? null : Number(raw)];
      }),
    );
    save.mutate(
      { path: { workspace_id: workspaceId }, body },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-4 border-t border-border pt-4">
      <div className="grid gap-4 sm:grid-cols-2">
        {NAMES.map((name) => {
          const [min, max] = QUOTAS[name];
          const standard = quotas.defaults[name];
          return (
            <Field
              key={name}
              label={t(`system.limits.quota.${name}`)}
              description={
                standard
                  ? t("system.quotas.default", { value: format.number(standard) })
                  : t("system.quotas.defaultNone")
              }
            >
              <FieldControl
                name={name}
                type="number"
                min={min}
                max={max}
                defaultValue={quotas.own[name] ?? ""}
              />
            </Field>
          );
        })}
      </div>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      <div className="flex justify-end">
        <Button type="submit" disabled={save.isPending}>
          {t("common.save")}
        </Button>
      </div>
    </form>
  );
}
