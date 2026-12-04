"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type AppKnowledgeBody, useApiErrorText } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  formChecked,
  formText,
  Panel,
  useToast,
} from "@/shared/ui";

import { useAppKnowledge, useKnowledgeBases, useSetAppKnowledge } from "./knowledge-queries";

function readAppKnowledge(form: FormData): AppKnowledgeBody {
  const threshold = formText(form, "score_threshold").trim();
  return {
    knowledge_base_ids: form.getAll("knowledge_base_ids").map(String),
    retrieval: {
      top_k: Number(formText(form, "top_k")),
      score_threshold: threshold ? Number(threshold) : null,
      show_sources: formChecked(form, "show_sources"),
    },
  };
}

/**
 * Which knowledge bases the app answers from, and how their results are merged. Each base
 * searches with its own method; the app's top K and threshold cut the merged list.
 */
export function AppKnowledgePanel({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const current = useAppKnowledge(appId);
  const save = useSetAppKnowledge();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    save.mutate(
      { path: { app_id: appId }, body: readAppKnowledge(new FormData(event.currentTarget)) },
      { onSuccess: () => toast.add({ title: t("knowledge.app.saved") }) },
    );
  }

  if (!current.data)
    return <FormError>{current.isError ? errorText(current.error) : null}</FormError>;
  const linked = new Set(current.data.knowledge_base_ids);
  const retrieval = current.data.retrieval;
  return (
    <Panel title={t("knowledge.app.title")} description={t("knowledge.app.hint")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <BaseChoices linked={linked} />
        <div className="grid gap-4 sm:grid-cols-2">
          <Field label={t("knowledge.topK")} description={t("knowledge.app.topKHint")}>
            <FieldControl
              name="top_k"
              type="number"
              required
              min={1}
              max={20}
              defaultValue={retrieval?.top_k ?? 4}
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
              defaultValue={retrieval?.score_threshold ?? undefined}
            />
          </Field>
        </div>
        <CheckboxField
          name="show_sources"
          label={t("knowledge.app.showSources")}
          defaultChecked={retrieval?.show_sources ?? true}
        />
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}

/** A checkbox per knowledge base of the workspace; the ticked ones are the app's. */
function BaseChoices({ linked }: { linked: ReadonlySet<string> }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const bases = useKnowledgeBases();
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-1 text-sm font-medium">{t("knowledge.app.bases")}</legend>
      <FormError>{bases.isError ? errorText(bases.error) : null}</FormError>
      {bases.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.app.noBases")}</p>
      ) : null}
      {bases.data?.map((kb) => (
        <CheckboxField
          key={kb.id}
          name="knowledge_base_ids"
          value={kb.id}
          label={`${kb.name} · ${t(`knowledge.searchModes.${kb.search_mode}`)}`}
          defaultChecked={linked.has(kb.id)}
        />
      ))}
    </fieldset>
  );
}
