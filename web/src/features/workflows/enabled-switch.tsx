"use client";

import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { cx, Switch, useToast } from "@/shared/ui";

import { useSetWorkflowEnabled } from "./workflow-queries";

/** Turns a workflow's triggers on or off, in the list and in the editor's bar. */
export function EnabledSwitch({
  workflow,
  describe = false,
  className,
}: {
  workflow: { id: string; name: string; enabled: boolean };
  /** Name the workflow for screen readers, where several switches share a page. */
  describe?: boolean;
  className?: string;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const enable = useSetWorkflowEnabled();
  return (
    <label
      className={cx(
        "flex cursor-pointer items-center gap-2 text-sm whitespace-nowrap text-muted",
        className,
      )}
    >
      {describe ? <span className="sr-only">{workflow.name}</span> : null}
      <span className="min-w-7 text-right">
        {t(workflow.enabled ? "workflows.canvas.isOn" : "workflows.canvas.isOff")}
      </span>
      <Switch
        checked={workflow.enabled}
        disabled={enable.isPending}
        onCheckedChange={(enabled) =>
          enable.mutate(
            { path: { workflow_id: workflow.id }, body: { enabled } },
            { onError: (error) => toast.add({ title: errorText(error) }) },
          )
        }
      />
    </label>
  );
}
