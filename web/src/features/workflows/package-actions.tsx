"use client";

import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useTranslation } from "react-i18next";
import { exportWorkflowPackageOptions } from "@/shared/api";
import { Button, DialogRoot, DialogContent, DialogClose, FormError } from "@/shared/ui";
import { saveBlob } from "./resource-settings";
export { ImportWorkflowButton } from "@/features/workflow-packages";

export function ExportWorkflowButton({
  workflowId,
  version,
}: {
  workflowId: string;
  version?: number;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <>
      <Button type="button" variant="ghost" onClick={() => setOpen(true)}>
        {t("workflows.resources.export")}
      </Button>
      <ExportWorkflowDialog
        workflowId={workflowId}
        version={version}
        open={open}
        onOpenChange={setOpen}
      />
    </>
  );
}

/** The export of the saved draft or of a version, to review before downloading it. */
export function ExportWorkflowDialog({
  workflowId,
  version,
  open,
  onOpenChange,
}: {
  workflowId: string;
  version?: number;
  open: boolean;
  onOpenChange: (open: boolean) => void;
}) {
  const { t } = useTranslation();
  const data = useQuery({
    ...exportWorkflowPackageOptions({ path: { workflow_id: workflowId }, query: { version } }),
    enabled: open,
    retry: false,
    staleTime: 0,
    gcTime: 0,
  });
  const raw = data.isSuccess && !data.isFetching ? JSON.stringify(data.data, null, 2) : "";
  return (
    <DialogRoot open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title={version ? t("workflows.version", { version }) : t("workflows.resources.newest")}
        description={t("workflows.resources.review")}
      >
        <pre className="my-4 max-h-[50vh] overflow-x-scroll overflow-y-auto rounded border border-border p-3 text-xs">
          {raw}
        </pre>
        {data.isError ? <FormError>{t("workflows.resources.failure")}</FormError> : null}
        <div className="flex justify-end gap-2">
          <DialogClose render={<Button variant="secondary" />}>{t("workflows.close")}</DialogClose>
          <Button
            type="button"
            disabled={!raw}
            onClick={() => saveBlob(new Blob([raw], { type: "application/json" }), "workflow.json")}
          >
            {t("workflows.resources.download")}
          </Button>
        </div>
      </DialogContent>
    </DialogRoot>
  );
}
