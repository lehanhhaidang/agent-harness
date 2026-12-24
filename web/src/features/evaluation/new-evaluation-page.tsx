"use client";

import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApps } from "@/features/apps";
import { ModelChoiceFields } from "@/features/providers";
import {
  type MetricResponse,
  type QuestionSetResponse,
  useApiErrorText,
  type VariantBody,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  Breadcrumbs,
  Button,
  FormError,
  PageHeader,
  PairedModelFields,
  Panel,
  PanelSkeleton,
  SelectField,
  Switch,
} from "@/shared/ui";

import { CriteriaFields } from "./criteria-fields";
import {
  costOf,
  EMPTY_DRAFT,
  type EvaluationDraft,
  needsJudge,
  requestOf,
  usableMetrics,
} from "./evaluation-draft";
import {
  useEmbeddingProviders,
  useMetrics,
  useQuestionSets,
  useStartEvaluation,
} from "./evaluation-queries";
import { VARIANT_NAMES } from "./evaluation-style";
import { MetricFields } from "./metric-fields";
import { VariantFields } from "./variant-fields";

type Change = (change: Partial<EvaluationDraft>) => void;

/** Choose an agent, questions, what to try, and how to score it; the cost shows before anything runs. */
export function NewEvaluationPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const metrics = useMetrics();
  const sets = useQuestionSets();
  const [draft, setDraft] = useState(EMPTY_DRAFT);
  const change: Change = (next) => setDraft((current) => ({ ...current, ...next }));
  const error = metrics.error ?? sets.error;
  const set = sets.data?.find((item) => item.id === draft.setId);

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref={ROUTES.evaluations}
        backLabel={t("evaluation.title")}
        items={[
          { label: t("evaluation.title"), href: ROUTES.evaluations },
          { label: t("evaluation.new.title") },
        ]}
      />
      <PageHeader title={t("evaluation.new.title")} description={t("evaluation.new.description")} />
      <FormError>{error ? errorText(error) : null}</FormError>
      {!error && (!metrics.data || !sets.data) ? <PanelSkeleton lines={3} /> : null}
      {metrics.data && sets.data ? (
        <>
          <SubjectPanel
            draft={draft}
            sets={sets.data.filter((item) => item.status === "ready")}
            onChange={change}
          />
          {draft.appId ? (
            <Variants
              key={draft.appId}
              appId={draft.appId}
              variants={draft.variants}
              onChange={(variants) => change({ variants })}
            />
          ) : null}
          <ScoringPanel draft={draft} metrics={metrics.data} set={set} onChange={change} />
          <StartPanel draft={draft} metrics={usableMetrics(draft, metrics.data, set)} set={set} />
        </>
      ) : null}
    </>
  );
}

function SubjectPanel({
  draft,
  sets,
  onChange,
}: {
  draft: EvaluationDraft;
  sets: QuestionSetResponse[];
  onChange: Change;
}) {
  const { t } = useTranslation();
  const apps = useApps();
  return (
    <Panel
      layout="split"
      title={t("evaluation.new.subject")}
      description={t("evaluation.new.subjectHint")}
    >
      <SelectField
        label={t("evaluation.new.agent")}
        value={draft.appId}
        placeholder={t("evaluation.new.chooseAgent")}
        // Another agent has another prompt, so what was tried with the last one no longer fits.
        onValueChange={(appId) => onChange({ appId, variants: EMPTY_DRAFT.variants })}
        options={(apps.data ?? []).map((app) => ({ value: app.id, label: app.name }))}
      />
      <SelectField
        label={t("evaluation.new.questions")}
        description={sets.length === 0 ? t("evaluation.new.noSets") : undefined}
        value={draft.setId}
        disabled={sets.length === 0}
        placeholder={t("evaluation.new.chooseQuestions")}
        onValueChange={(setId) => onChange({ setId })}
        options={sets.map((set) => ({
          value: set.id,
          label: `${set.name} (${t("evaluation.sets.size", { count: set.questions })})`,
        }))}
      />
      <label className="flex cursor-pointer items-start gap-3 text-sm">
        <Switch
          checked={draft.useTools}
          onCheckedChange={(useTools) => onChange({ useTools })}
          aria-label={t("evaluation.new.useTools")}
        />
        <span className="flex flex-col gap-0.5">
          <span className="font-medium">{t("evaluation.new.useTools")}</span>
          <span className="text-xs text-muted">{t("evaluation.new.useToolsHint")}</span>
        </span>
      </label>
    </Panel>
  );
}

function Variants({
  appId,
  variants,
  onChange,
}: {
  appId: string;
  variants: VariantBody[];
  onChange: (variants: VariantBody[]) => void;
}) {
  const { t } = useTranslation();
  const compares = variants.length > 1;
  return (
    <>
      {variants.map((variant, index) => (
        <VariantFields
          key={index}
          appId={appId}
          title={
            compares
              ? t("evaluation.variant", { name: VARIANT_NAMES[index] })
              : t("evaluation.new.answersWith")
          }
          value={variant}
          onChange={(next) =>
            onChange(variants.map((current, at) => (at === index ? next : current)))
          }
          actions={
            index > 0 ? (
              <Button size="sm" variant="secondary" onClick={() => onChange(variants.slice(0, 1))}>
                {t("common.remove")}
              </Button>
            ) : null
          }
        />
      ))}
      {compares ? null : (
        <div>
          <Button variant="secondary" onClick={() => onChange([...variants, {}])}>
            {t("evaluation.new.compare")}
          </Button>
        </div>
      )}
    </>
  );
}

function ScoringPanel({
  draft,
  metrics,
  set,
  onChange,
}: {
  draft: EvaluationDraft;
  metrics: MetricResponse[];
  set: QuestionSetResponse | undefined;
  onChange: Change;
}) {
  const { t } = useTranslation();
  const embeddings = useEmbeddingProviders();
  const usable = usableMetrics(draft, metrics, set);
  return (
    <Panel
      layout="split"
      title={t("evaluation.new.scoring")}
      description={t("evaluation.new.scoringHint")}
    >
      <MetricFields
        metrics={metrics}
        chosen={draft.metrics}
        hasExpectedAnswers={set === undefined || set.with_expected_answer > 0}
        onChange={(chosen) => onChange({ metrics: chosen })}
      />
      <CriteriaFields
        criteria={draft.criteria}
        ofQuestions={set?.with_criterion ?? 0}
        onChange={(criteria) => onChange({ criteria })}
      />
      {needsJudge(draft, usable, set) ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">{t("evaluation.new.judge")}</legend>
          <p className="text-xs text-muted">{t("evaluation.new.judgeHint")}</p>
          <ModelChoiceFields
            value={draft.judge ?? { provider: null, model: null }}
            emptyLabel={t("evaluation.new.chooseModel")}
            onCommit={({ provider, model }) =>
              onChange({ judge: provider && model ? { provider, model } : null })
            }
          />
        </fieldset>
      ) : null}
      {usable.some((metric) => metric.needs_embedding) ? (
        <fieldset className="flex flex-col gap-2">
          <legend className="mb-1 text-sm font-medium">{t("evaluation.new.embedding")}</legend>
          <p className="text-xs text-muted">{t("evaluation.new.embeddingHint")}</p>
          <PairedModelFields
            provider={draft.embedding?.provider ?? null}
            model={draft.embedding?.model ?? null}
            loading={!embeddings.data && !embeddings.isError}
            emptyLabel={t("evaluation.new.chooseModel")}
            options={(embeddings.data ?? []).map((item) => ({
              value: item.name,
              label: item.configured
                ? item.label
                : t("model.notConfigured", { provider: item.label }),
            }))}
            providerLabel={t("model.provider")}
            modelLabel={t("model.model")}
            modelPlaceholder="text-embedding-3-small"
            fixedModelsByProvider={Object.fromEntries(
              (embeddings.data ?? [])
                .filter((item) => item.models?.length)
                .map((item) => [item.name, item.models ?? []]),
            )}
            onCommit={({ provider, model }) =>
              onChange({ embedding: provider && model ? { provider, model } : null })
            }
          />
        </fieldset>
      ) : null}
    </Panel>
  );
}

function StartPanel({
  draft,
  metrics,
  set,
}: {
  draft: EvaluationDraft;
  metrics: MetricResponse[];
  set: QuestionSetResponse | undefined;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const router = useRouter();
  const start = useStartEvaluation();
  const request = requestOf(draft, metrics, set);
  const cost = set ? costOf(draft, metrics, set) : null;

  return (
    <Panel>
      <div className="flex flex-wrap items-center justify-between gap-4">
        <p role="status" className="text-sm text-muted">
          {"gap" in request || !cost
            ? t(`evaluation.new.gaps.${"gap" in request ? request.gap : "questions"}`)
            : t("evaluation.new.cost", {
                answers: format.number(cost.answers),
                calls: format.number(cost.judgeCalls),
              })}
        </p>
        <Button
          disabled={"gap" in request || start.isPending}
          onClick={() => {
            if ("gap" in request) return;
            start.mutate(
              { body: request.body },
              { onSuccess: (evaluation) => router.push(ROUTES.evaluation(evaluation.id)) },
            );
          }}
        >
          {t("evaluation.new.start")}
        </Button>
      </div>
      <FormError>{start.isError ? errorText(start.error) : null}</FormError>
    </Panel>
  );
}
