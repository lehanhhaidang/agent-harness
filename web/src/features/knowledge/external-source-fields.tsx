"use client";

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { KnowledgeBaseResponse } from "@/shared/api";
import {
  Field,
  FieldControl,
  FieldSkeleton,
  Panel,
  type SaveIndicatorState,
  SelectField,
} from "@/shared/ui";

import { useExternalApis } from "./knowledge-queries";

export function ExternalSourceFields({
  kb,
  saveState,
  savingLabel,
  savedLabel,
  onCommit,
}: {
  kb: KnowledgeBaseResponse;
  saveState?: SaveIndicatorState;
  savingLabel?: ReactNode;
  savedLabel?: ReactNode;
  onCommit: (apiIdOverride?: string) => void;
}) {
  const { t } = useTranslation();
  return (
    <Panel
      title={t("knowledge.external.source")}
      saveState={saveState}
      savingLabel={savingLabel}
      savedLabel={savedLabel}
    >
      <ExternalConnectionSelect
        current={kb.external?.api_id ?? ""}
        onSelect={(apiId) => onCommit(apiId)}
      />
      <Field label={t("knowledge.external.knowledgeId")}>
        <FieldControl
          name="knowledge_id"
          required
          maxLength={512}
          defaultValue={kb.external?.knowledge_id}
          onBlur={() => onCommit()}
        />
      </Field>
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label={t("knowledge.topK")}>
          <FieldControl
            name="top_k"
            type="number"
            required
            min={1}
            max={20}
            defaultValue={kb.retrieval?.top_k ?? 4}
            onBlur={() => onCommit()}
          />
        </Field>
        <Field
          label={t("knowledge.scoreThreshold")}
          description={t("knowledge.scoreThresholdHint")}
        >
          <FieldControl
            name="score_threshold"
            type="number"
            min={0}
            max={1}
            step={0.05}
            defaultValue={kb.retrieval?.score_threshold ?? undefined}
            onBlur={() => onCommit()}
          />
        </Field>
      </div>
    </Panel>
  );
}

function ExternalConnectionSelect({
  current,
  onSelect,
}: {
  current: string;
  onSelect: (apiId: string) => void;
}) {
  const { t } = useTranslation();
  const apis = useExternalApis();
  if (!apis.data && !apis.isError) {
    return (
      <FieldSkeleton
        name="api_id"
        defaultValue={current}
        label={t("knowledge.external.connection")}
      />
    );
  }
  const options = apis.data ?? [{ id: current, name: current }];
  return (
    <SelectField
      name="api_id"
      label={t("knowledge.external.connection")}
      defaultValue={current}
      onValueChange={onSelect}
      options={options.map((api) => ({ value: api.id, label: api.name }))}
      required
    />
  );
}
