"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, FormError } from "@/shared/ui";

import { useRotateWorkflowWebhook, useWorkflowWebhook } from "./workflow-queries";

/** The address that starts the workflow, with copy, rotate, and a sample call (spec P4-06, item 3). */
export function WebhookAddress({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const address = useWorkflowWebhook(workflowId, true);
  const rotate = useRotateWorkflowWebhook(workflowId);
  if (address.isError) return <FormError>{errorText(address.error)}</FormError>;
  if (!address.data) return null;
  const shown = address.data.url ?? address.data.path;
  return (
    <div className="flex flex-col gap-2 rounded-control border border-border p-3 text-sm">
      <span className="font-medium">{t("workflows.start.webhookAddress")}</span>
      <code className="break-all text-xs">{shown}</code>
      {address.data.url ? null : (
        <span className="text-xs text-muted">{t("workflows.start.publicUrlHint")}</span>
      )}
      <pre className="overflow-auto rounded bg-foreground/6 p-2 text-[11px]">
        {`curl -X POST ${shown} -H 'Content-Type: application/json' -d '{"title": "Hello"}'`}
      </pre>
      <div className="flex gap-2">
        <Button variant="secondary" onClick={() => navigator.clipboard.writeText(shown)}>
          {t("workflows.copy")}
        </Button>
        <Button
          variant="ghost"
          disabled={rotate.isPending}
          onClick={() => rotate.mutate({ path: { workflow_id: workflowId } })}
        >
          {t("workflows.rotate")}
        </Button>
      </div>
    </div>
  );
}
