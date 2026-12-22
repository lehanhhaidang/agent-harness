"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { Button, FormError } from "@/shared/ui";

import { Group } from "./node-fields";
import { useRotateWorkflowForm, useWorkflowForm } from "./workflow-queries";

/** The page with the workflow's form. Without `PUBLIC_URL` it is on the address the admin is using now. */
export function FormAddress({ workflowId }: { workflowId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const address = useWorkflowForm(workflowId);
  const rotate = useRotateWorkflowForm(workflowId);
  if (address.isError) return <FormError>{errorText(address.error)}</FormError>;
  if (!address.data) return null;
  const shown = address.data.url ?? `${window.location.origin}${address.data.path}`;
  return (
    <Group label={t("workflows.start.formAddress")} hint={t("workflows.start.formAddressHint")}>
      <a
        href={address.data.path}
        target="_blank"
        rel="noreferrer"
        className="rounded-control bg-foreground/5 p-2 font-mono text-xs break-all underline-offset-2 hover:underline"
      >
        {shown}
      </a>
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
