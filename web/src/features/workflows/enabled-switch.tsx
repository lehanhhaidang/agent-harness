"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText, type WorkflowUseResponse } from "@/shared/api";
import { Button, cx, DialogContent, DialogRoot, Switch, useToast } from "@/shared/ui";

import { useSetWorkflowEnabled } from "./workflow-queries";
import { useReadWorkflowUses, WorkflowUses } from "./workflow-uses";

/** Turns a workflow on or off, in the list and in the editor's bar. */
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
  const readUses = useReadWorkflowUses();
  const [checking, setChecking] = useState(false);
  const [uses, setUses] = useState<WorkflowUseResponse[]>([]);

  const fail = (error: unknown) => toast.add({ title: errorText(error) });
  const set = (enabled: boolean) =>
    enable.mutate({ path: { workflow_id: workflow.id }, body: { enabled } }, { onError: fail });

  /** Turning off takes the workflow from the agents that start it, so what uses it is named first. */
  async function turnOff() {
    setChecking(true);
    try {
      const found = await readUses(workflow.id);
      if (found.length) setUses(found);
      else set(false);
    } catch (error) {
      fail(error);
    }
    setChecking(false);
  }

  return (
    <>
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
          disabled={enable.isPending || checking}
          onCheckedChange={(enabled) => (enabled ? set(true) : void turnOff())}
        />
      </label>
      <DialogRoot open={uses.length > 0} onOpenChange={() => setUses([])}>
        <DialogContent
          title={t("workflows.turnOffTitle", { name: workflow.name })}
          description={t("workflows.turnOffHint")}
        >
          <div className="flex flex-col gap-4">
            <WorkflowUses uses={uses} />
            <div className="flex justify-end gap-2">
              <Button variant="secondary" onClick={() => setUses([])}>
                {t("common.cancel")}
              </Button>
              <Button
                variant="danger"
                onClick={() => {
                  setUses([]);
                  set(false);
                }}
              >
                {t("workflows.turnOff")}
              </Button>
            </div>
          </div>
        </DialogContent>
      </DialogRoot>
    </>
  );
}
