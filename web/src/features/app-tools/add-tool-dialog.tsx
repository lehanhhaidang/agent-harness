"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppResponse,
  type AvailableToolResponse,
  type PolicyLimitsResponse,
  useApiErrorText,
} from "@/shared/api";
import { Button, DialogContent, DialogRoot, FormError, SkeletonLines, useToast } from "@/shared/ui";

import {
  useAdmitsVisitors,
  useAttachTool,
  useAttachTools,
  useAvailableTools,
} from "./app-tool-queries";
import { PolicyForm } from "./policy-form";
import { ToolPicker } from "./tool-picker";

type DialogProps = { app: AppResponse; limits: PolicyLimitsResponse };

/** Pick one or more tools to attach, or configure a single tool's policy before attaching. */
export function AddToolDialog(props: DialogProps) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const [configuring, setConfiguring] = useState(false);
  return (
    <>
      <Button
        onClick={() => {
          setConfiguring(false);
          setOpen(true);
        }}
      >
        {t("appTools.add")}
      </Button>
      <DialogRoot
        open={open}
        onOpenChange={(next) => {
          setOpen(next);
          if (!next) setConfiguring(false);
        }}
      >
        <DialogContent
          title={t("appTools.add")}
          className={configuring ? "sm:max-w-2xl!" : "sm:max-w-4xl!"}
        >
          <AddToolSteps
            {...props}
            onConfiguringChange={setConfiguring}
            onClose={() => {
              setConfiguring(false);
              setOpen(false);
            }}
          />
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function AddToolSteps({
  app,
  limits,
  onConfiguringChange,
  onClose,
}: DialogProps & { onConfiguringChange: (configuring: boolean) => void; onClose: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const available = useAvailableTools(app.id);
  const visitors = useAdmitsVisitors(app.id);
  const attachOne = useAttachTool();
  const attachMany = useAttachTools();
  const [picked, setPicked] = useState<AvailableToolResponse | null>(null);
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  const [bulkError, setBulkError] = useState<string | null>(null);

  function openConfigure(tool: AvailableToolResponse) {
    attachOne.reset();
    setBulkError(null);
    setPicked(tool);
    onConfiguringChange(true);
  }

  function closeConfigure() {
    setPicked(null);
    onConfiguringChange(false);
  }

  function submitMany(tools: AvailableToolResponse[]) {
    setBulkError(null);
    attachMany.mutate(
      { appId: app.id, tools },
      {
        onSuccess: ({ attached, failed }) => {
          if (failed.length === 0) {
            toast.add({ title: t("appTools.attachedMany", { count: attached.length }) });
            onClose();
            return;
          }
          setSelected(new Set(failed.map((item) => item.tool)));
          const reason = errorText(failed[0]?.error);
          setBulkError(
            attached.length > 0
              ? t("appTools.attachPartialError", {
                  attached: attached.length,
                  failed: failed.length,
                  reason,
                })
              : reason,
          );
        },
      },
    );
  }

  if (available.isError) return <FormError>{errorText(available.error)}</FormError>;
  if (!available.data) return <SkeletonLines rows={5} label={t("common.loading")} />;
  if (!picked) {
    return (
      <ToolPicker
        tools={available.data}
        selected={selected}
        pending={attachMany.isPending}
        error={bulkError}
        onSelectedChange={setSelected}
        onConfigure={openConfigure}
        onAttachMany={submitMany}
      />
    );
  }
  return (
    <div className="flex flex-col gap-4">
      <div>
        <code className="text-sm font-medium">{picked.tool}</code>
        <p className="line-clamp-3 text-sm text-muted">{picked.description}</p>
      </div>
      <PolicyForm
        tool={{
          ...picked,
          description: picked.description,
          policy: picked.suggested_policy,
          unavailable: null,
        }}
        visitors={visitors}
        limits={limits}
        submitLabel={t("appTools.attach")}
        pending={attachOne.isPending}
        error={attachOne.isError ? errorText(attachOne.error) : null}
        onCancel={closeConfigure}
        onSubmit={(policy) =>
          attachOne.mutate(
            { path: { app_id: app.id }, body: { tool: picked.tool, ...policy } },
            {
              onSuccess: () => {
                toast.add({ title: t("appTools.attached", { name: picked.tool }) });
                onClose();
              },
            },
          )
        }
      />
    </div>
  );
}
