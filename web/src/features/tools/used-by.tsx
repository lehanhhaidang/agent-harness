"use client";

import { useTranslation } from "react-i18next";

import { type ToolSource, useApiErrorText } from "@/shared/api";
import { ConfirmButton, FormError } from "@/shared/ui";

import { useUsedBy } from "./tool-queries";

/** "Attached to 2 apps", so an admin sees what a change reaches. */
export function UsedBy({ source, id }: { source: ToolSource; id: string }) {
  const { t } = useTranslation();
  const apps = useUsedBy(source, id);
  return (
    <span className="text-xs text-muted" title={apps.join(", ")}>
      {apps.length ? t("tools.usedBy", { count: apps.length }) : t("tools.unused")}
    </span>
  );
}

/** Deletes something that provides tools, after naming the apps that lose them. */
export function DeleteToolSource({
  source,
  id,
  name,
  remove,
  onDelete,
}: {
  source: ToolSource;
  id: string;
  name: string;
  remove: { isPending: boolean; isError: boolean; error: unknown };
  onDelete: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const apps = useUsedBy(source, id);
  return (
    <>
      <ConfirmButton
        title={t("tools.deleteTitle", { name })}
        description={
          apps.length
            ? t("tools.deleteUsed", { count: apps.length, apps: apps.join(", ") })
            : t("tools.deleteUnused")
        }
        confirmLabel={t("common.delete")}
        cancelLabel={t("common.cancel")}
        disabled={remove.isPending}
        onConfirm={onDelete}
      >
        {t("common.delete")}
      </ConfirmButton>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </>
  );
}
