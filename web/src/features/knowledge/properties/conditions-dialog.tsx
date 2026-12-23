"use client";

import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import type { KnowledgeBaseResponse, PropertyConditionBody } from "@/shared/api";
import { FormDialog } from "@/shared/ui";

import { ConditionsEditor } from "./conditions-editor";
import { type ConditionDraft, toConditions, toDrafts } from "./property-values";

/** The conditions an agent always applies to one knowledge base. */
export function ConditionsDialog({
  kb,
  conditions,
  error,
  pending,
  onOpen,
  onSave,
}: {
  kb: KnowledgeBaseResponse;
  conditions: readonly PropertyConditionBody[];
  error: ReactNode;
  pending: boolean;
  onOpen: () => void;
  onSave: (conditions: PropertyConditionBody[], close: () => void) => void;
}) {
  const { t } = useTranslation();
  const [drafts, setDrafts] = useState<ConditionDraft[]>([]);

  return (
    <FormDialog
      label={
        conditions.length > 0
          ? t("knowledge.properties.conditionsCount", { count: conditions.length })
          : t("knowledge.properties.conditions")
      }
      submitLabel={t("common.save")}
      variant="secondary"
      title={t("knowledge.properties.conditionsFor", { name: kb.name })}
      description={t("knowledge.properties.conditionsHint")}
      cancelLabel={t("common.cancel")}
      wide
      error={error}
      pending={pending}
      onOpen={() => {
        setDrafts(toDrafts(conditions));
        onOpen();
      }}
      onSubmit={(_, close) => onSave(toConditions(drafts, kb.property_fields), close)}
    >
      <ConditionsEditor fields={kb.property_fields} drafts={drafts} onChange={setDrafts} />
    </FormDialog>
  );
}
