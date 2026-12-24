"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { useTranslation } from "react-i18next";

import {
  forgetWorkflowMarkMutation,
  listWorkflowMarksOptions,
  useApiErrorText,
} from "@/shared/api";
import { ConfirmButton, FormError } from "@/shared/ui";

import { useRunErrorText } from "./problem-text";

/** How far earlier runs of a Remove duplicates step got, with a way to start over (spec W10-07). */
export function NewestSoFar({ workflowId, node }: { workflowId: string; node: string }) {
  const { t } = useTranslation();
  const errorText = useRunErrorText();
  const marks = useQuery(listWorkflowMarksOptions({ path: { workflow_id: workflowId } }));
  const forget = useMutation({
    ...forgetWorkflowMarkMutation(),
    onSuccess: () => marks.refetch(),
  });
  const value = marks.data?.find((mark) => mark.node === node)?.value;
  if (!value) return null;
  return (
    <div className="flex flex-wrap items-center gap-2 text-sm">
      <p className="min-w-0 flex-1 break-all">{t("workflows.extras.newest", { value })}</p>
      <ConfirmButton
        variant="ghost"
        title={t("workflows.extras.startOver")}
        description={t("workflows.extras.startOverHint")}
        confirmLabel={t("workflows.extras.startOver")}
        cancelLabel={t("common.cancel")}
        disabled={forget.isPending}
        onConfirm={() => forget.mutate({ path: { workflow_id: workflowId, node } })}
      >
        {t("workflows.extras.startOver")}
      </ConfirmButton>
      {forget.isError ? <FormError>{errorText(forget.error)}</FormError> : null}
    </div>
  );
}
