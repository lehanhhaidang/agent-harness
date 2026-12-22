"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, FormError } from "@/shared/ui";

import { Group } from "./node-fields";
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
    <Group
      label={t("workflows.start.webhookAddress")}
      hint={address.data.url ? undefined : t("workflows.start.publicUrlHint")}
    >
      <code className="rounded-control bg-foreground/5 p-2 text-xs break-all">{shown}</code>
      <pre className="overflow-x-scroll rounded-control bg-foreground/5 p-2 text-xs">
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
    </Group>
  );
}
