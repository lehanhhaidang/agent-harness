"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Button, DialogClose, DialogContent, DialogRoot, FormError } from "@/shared/ui";

import { useRestoreWorkflowVersion, useWorkflowVersions } from "./workflow-queries";
import { ExportWorkflowButton } from "./package-actions";

/** Published versions, newest first, each restorable to the draft (spec P4-06, item 5). */
export function VersionsDialog({
  workflowId,
  onRestored,
}: {
  workflowId: string;
  /** The draft was replaced: the canvas starts again from it. */
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button variant="ghost" onClick={() => setOpen(true)}>
        {t("workflows.versions")}
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent title={t("workflows.versions")} description={t("workflows.versionsHint")}>
          {open ? (
            <VersionList
              workflowId={workflowId}
              onRestored={() => {
                setOpen(false);
                onRestored();
              }}
            />
          ) : null}
          <div className="mt-4 flex justify-end">
            <DialogClose render={<Button variant="secondary" />}>
              {t("workflows.close")}
            </DialogClose>
          </div>
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function VersionList({ workflowId, onRestored }: { workflowId: string; onRestored: () => void }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const versions = useWorkflowVersions(workflowId);
  const restore = useRestoreWorkflowVersion();
  if (versions.isError) return <FormError>{errorText(versions.error)}</FormError>;
  if (!versions.data?.length)
    return <p className="text-sm text-muted">{t("workflows.noVersions")}</p>;
  return (
    <ul className="flex flex-col divide-y divide-border">
      {versions.data.map((version) => (
        <li key={version.version} className="flex items-center justify-between gap-3 py-2 text-sm">
          <span>
            {t("workflows.version", { version: version.version })}
            <span className="ml-2 text-xs text-muted">{format.dateTime(version.published_at)}</span>
          </span>
          <ExportWorkflowButton workflowId={workflowId} version={version.version} />
          <Button
            variant="secondary"
            disabled={restore.isPending}
            onClick={() =>
              restore.mutate(
                { path: { workflow_id: workflowId, version: version.version } },
                { onSuccess: onRestored },
              )
            }
          >
            {t("workflows.restore")}
          </Button>
        </li>
      ))}
      <FormError>{restore.isError ? errorText(restore.error) : null}</FormError>
    </ul>
  );
}
