"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApps } from "@/features/apps";
import { ModelChoiceFields } from "@/features/providers";
import {
  type EvaluationModelBody,
  type GenerateQuestionsBody,
  type QuestionKind,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  CheckboxField,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  SelectField,
  SkeletonLines,
} from "@/shared/ui";

import { useAgentKnowledge, useGenerateQuestions, useReadyDocuments } from "./evaluation-queries";

const KINDS: readonly QuestionKind[] = ["direct", "situational", "two_part", "out_of_scope"];
const DEFAULT_QUESTIONS = 20;

type Draft = {
  appId: string | null;
  /** Null until the admin changes them: then every knowledge base is used. */
  baseIds: string[] | null;
  /** Null takes every document. */
  documentIds: string[] | null;
  questions: number;
  kinds: readonly QuestionKind[];
  model: EvaluationModelBody | null;
};

const EMPTY: Draft = {
  appId: null,
  baseIds: null,
  documentIds: null,
  questions: DEFAULT_QUESTIONS,
  kinds: KINDS,
  model: null,
};

/** Writes a question set from an agent's documents; how many model calls that takes shows first (spec P7-05a). */
export function GenerateQuestionsDialog() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const router = useRouter();
  const apps = useApps();
  const generate = useGenerateQuestions();
  const [draft, setDraft] = useState(EMPTY);
  const change = (next: Partial<Draft>) => setDraft((current) => ({ ...current, ...next }));
  const knowledge = useAgentKnowledge(draft.appId);
  const baseIds = draft.baseIds ?? knowledge.data?.map((base) => base.id) ?? [];
  const request = requestOf(draft, baseIds);

  return (
    <FormDialog
      label={t("evaluation.generate.title")}
      submitLabel={t("evaluation.generate.start")}
      variant="secondary"
      title={t("evaluation.generate.title")}
      description={t("evaluation.generate.description")}
      cancelLabel={t("common.cancel")}
      error={generate.isError ? errorText(generate.error) : null}
      pending={generate.isPending || request === null}
      wide
      onOpen={() => {
        setDraft(EMPTY);
        generate.reset();
      }}
      onSubmit={(form) => {
        if (request === null) return;
        generate.mutate(
          { body: { ...request, name: formText(form, "name") } },
          { onSuccess: (created) => router.push(ROUTES.questionSet(created.id)) },
        );
      }}
    >
      <Field label={t("evaluation.generate.name")}>
        <FieldControl name="name" required maxLength={200} />
      </Field>
      <SelectField
        label={t("evaluation.new.agent")}
        value={draft.appId}
        placeholder={t("evaluation.new.chooseAgent")}
        onValueChange={(appId) => change({ appId, baseIds: null, documentIds: null })}
        options={(apps.data ?? []).map((app) => ({ value: app.id, label: app.name }))}
      />
      {draft.appId ? (
        <>
          <FormError>{knowledge.error ? errorText(knowledge.error) : null}</FormError>
          {!knowledge.data && !knowledge.error ? (
            <SkeletonLines rows={2} label={t("common.loading")} />
          ) : null}
          {knowledge.data?.length === 0 ? (
            <p className="text-sm text-danger">{t("evaluation.generate.noKnowledge")}</p>
          ) : null}
          {knowledge.data?.length ? (
            <CheckList
              legend={t("evaluation.generate.knowledge")}
              items={knowledge.data.map((base) => ({ value: base.id, label: base.name }))}
              chosen={baseIds}
              // Documents of a base that was left out would be refused.
              onChange={(next) => change({ baseIds: next, documentIds: null })}
            />
          ) : null}
          {baseIds.length > 0 ? (
            <DocumentFields
              baseIds={baseIds}
              chosen={draft.documentIds}
              onChange={(documentIds) => change({ documentIds })}
            />
          ) : null}
        </>
      ) : null}
      <CheckList
        legend={t("evaluation.generate.kinds")}
        items={KINDS.map((kind) => ({
          value: kind,
          label: t(`evaluation.generate.kind.${kind}.name`),
          hint: t(`evaluation.generate.kind.${kind}.hint`),
        }))}
        chosen={draft.kinds}
        onChange={(kinds) => change({ kinds })}
      />
      <Field label={t("evaluation.generate.count")}>
        <FieldControl
          type="number"
          required
          min={1}
          step={1}
          value={Number.isNaN(draft.questions) ? "" : draft.questions}
          onChange={(event) => change({ questions: event.currentTarget.valueAsNumber })}
        />
      </Field>
      <fieldset className="flex flex-col gap-2">
        <legend className="mb-1 text-sm font-medium">{t("evaluation.generate.model")}</legend>
        <ModelChoiceFields
          value={draft.model ?? { provider: null, model: null }}
          emptyLabel={t("evaluation.new.chooseModel")}
          onCommit={({ provider, model }) =>
            change({ model: provider && model ? { provider, model } : null })
          }
        />
      </fieldset>
      <p role="status" className="text-sm text-muted">
        {request
          ? t("evaluation.generate.cost", {
              calls: format.number(request.questions * 2),
              most: format.number(Math.ceil(request.questions * 1.5) * 2),
            })
          : t("evaluation.generate.gap")}
      </p>
    </FormDialog>
  );
}

/** Null while something is missing. */
function requestOf(draft: Draft, baseIds: string[]): Omit<GenerateQuestionsBody, "name"> | null {
  const { appId, documentIds, kinds, model, questions } = draft;
  const incomplete =
    !baseIds.length || !kinds.length || documentIds?.length === 0 || !(questions >= 1);
  if (!appId || !model || incomplete) return null;
  return {
    app_id: appId,
    knowledge_base_ids: baseIds,
    document_ids: documentIds,
    questions: Math.trunc(questions),
    kinds: [...kinds],
    model,
  };
}

function DocumentFields({
  baseIds,
  chosen,
  onChange,
}: {
  baseIds: string[];
  chosen: string[] | null;
  onChange: (documentIds: string[] | null) => void;
}) {
  const { t } = useTranslation();
  const documents = useReadyDocuments(chosen === null ? [] : baseIds);
  return (
    <>
      <SelectField
        label={t("evaluation.generate.documents")}
        value={chosen === null ? "all" : "some"}
        onValueChange={(next) => onChange(next === "all" ? null : [])}
        options={[
          { value: "all", label: t("evaluation.generate.allDocuments") },
          { value: "some", label: t("evaluation.generate.someDocuments") },
        ]}
      />
      {chosen === null ? null : (
        <div className="max-h-48 overflow-y-auto rounded-control border border-border p-3">
          {documents.pending ? <SkeletonLines rows={3} label={t("common.loading")} /> : null}
          {!documents.pending && documents.items.length === 0 ? (
            <p className="text-sm text-muted">{t("evaluation.generate.noDocuments")}</p>
          ) : null}
          <CheckList
            legend={null}
            items={documents.items.map((item) => ({ value: item.id, label: item.name }))}
            chosen={chosen}
            onChange={onChange}
          />
        </div>
      )}
    </>
  );
}

function CheckList<Value extends string>({
  legend,
  items,
  chosen,
  onChange,
}: {
  legend: string | null;
  items: { value: Value; label: string; hint?: string }[];
  chosen: readonly Value[];
  onChange: (chosen: Value[]) => void;
}) {
  return (
    <fieldset className="flex flex-col gap-2">
      {legend ? <legend className="mb-1 text-sm font-medium">{legend}</legend> : null}
      {items.map(({ value, label, hint }) => (
        <CheckboxField
          key={value}
          checked={chosen.includes(value)}
          onCheckedChange={(checked) =>
            onChange(checked ? [...chosen, value] : chosen.filter((item) => item !== value))
          }
          label={
            <span className="flex flex-col">
              {label}
              {hint ? <span className="text-xs text-muted">{hint}</span> : null}
            </span>
          }
        />
      ))}
    </fieldset>
  );
}
