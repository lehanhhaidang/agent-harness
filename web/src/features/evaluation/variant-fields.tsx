"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { ModelChoiceFields } from "@/features/providers";
import type { VariantBody } from "@/shared/api";
import { Panel, SelectField, TextareaField } from "@/shared/ui";

import { useAgentPrompt } from "./evaluation-queries";

const MAX_PROMPT_LENGTH = 100_000;

/** What one variant answers with: the agent as it runs now, or another prompt, another model, or both. */
export function VariantFields({
  appId,
  title,
  value,
  actions,
  onChange,
}: {
  appId: string;
  title: string;
  value: VariantBody;
  actions?: React.ReactNode;
  onChange: (value: VariantBody) => void;
}) {
  const { t } = useTranslation();
  const prompt = useAgentPrompt(appId);
  const [half, setHalf] = useState(value.model ?? null);

  return (
    <Panel title={title} actions={actions} layout="split">
      <SelectField
        label={t("evaluation.new.prompt")}
        value={value.prompt == null ? "published" : "custom"}
        disabled={!prompt.data}
        onValueChange={(next) =>
          // The draft is what the admin is most likely trying out.
          onChange({ ...value, prompt: next === "custom" ? (prompt.data?.draft ?? "") : null })
        }
        options={[
          { value: "published", label: t("evaluation.new.publishedPrompt") },
          { value: "custom", label: t("evaluation.new.customPrompt") },
        ]}
      />
      {value.prompt == null ? null : (
        <TextareaField
          label={t("evaluation.new.customPrompt")}
          description={t("evaluation.new.customPromptHint")}
          rows={8}
          maxLength={MAX_PROMPT_LENGTH}
          value={value.prompt}
          onChange={(event) => onChange({ ...value, prompt: event.target.value })}
        />
      )}
      <ModelChoiceFields
        value={half ?? { provider: null, model: null }}
        emptyLabel={t("evaluation.new.agentModel")}
        onCommit={({ provider, model }) => {
          const chosen = provider && model ? { provider, model } : null;
          setHalf(chosen);
          onChange({ ...value, model: chosen });
        }}
      />
    </Panel>
  );
}
