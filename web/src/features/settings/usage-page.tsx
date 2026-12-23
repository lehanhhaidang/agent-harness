"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { FormError, PageHeader, Panel, PanelSkeleton } from "@/shared/ui";

import { useWorkspaceUsage } from "./settings-queries";
import { UsageList } from "./usage-list";

/** How much of its limits this workspace uses. */
export function UsagePage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const usage = useWorkspaceUsage();

  return (
    <>
      <PageHeader title={t("settings.usage.title")} description={t("settings.usage.description")} />
      <FormError>{usage.isError ? errorText(usage.error) : null}</FormError>
      {!usage.data && !usage.isError ? <PanelSkeleton label={t("common.loading")} /> : null}
      {usage.data ? (
        <Panel>
          <UsageList usage={usage.data} />
        </Panel>
      ) : null}
    </>
  );
}
