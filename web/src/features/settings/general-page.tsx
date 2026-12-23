"use client";

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { PageHeader, Panel, useToast } from "@/shared/ui";

import { NameForm } from "./name-form";
import { useRenameWorkspace } from "./settings-queries";

/** The workspace's name; `children` adds the settings other features own. */
export function GeneralPage({ children }: { children?: ReactNode }) {
  const { t } = useTranslation();
  const toast = useToast();
  const admin = useCurrentAdmin();
  const rename = useRenameWorkspace();

  return (
    <>
      <PageHeader
        title={t("settings.nav.general")}
        description={t("settings.general.description")}
      />
      <Panel>
        <NameForm
          label={t("setup.workspaceName")}
          name={admin.workspace_name}
          error={rename.error}
          saving={rename.isPending}
          onSave={(name) =>
            rename.mutate(
              { body: { name } },
              { onSuccess: () => toast.add({ title: t("common.saved") }) },
            )
          }
        />
      </Panel>
      {children}
    </>
  );
}
