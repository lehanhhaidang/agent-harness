"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type EvaluationResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import { Badge, FormError, ListCard, ListCardSkeleton, PageHeader, Tabs } from "@/shared/ui";

import { useEvaluations } from "./evaluation-queries";
import { LINK_BUTTON_CLASS, STATUS_TONES } from "./evaluation-style";
import { QuestionSets } from "./question-sets";

/** Evaluations and the question sets they use (spec P7-02). */
export function EvaluationPage() {
  const { t } = useTranslation();
  const [tab, setTab] = useState(useSearchParams().get("tab") === "sets" ? "sets" : "runs");
  return (
    <>
      <PageHeader
        title={t("evaluation.title")}
        description={t("evaluation.description")}
        actions={
          <Link href={ROUTES.evaluationNew} className={LINK_BUTTON_CLASS}>
            {t("evaluation.new.title")}
          </Link>
        }
      />
      <Tabs
        label={t("evaluation.title")}
        value={tab}
        onValueChange={setTab}
        items={[
          { value: "runs", label: t("evaluation.runs"), content: <EvaluationList /> },
          { value: "sets", label: t("evaluation.sets.title"), content: <QuestionSets /> },
        ]}
      />
    </>
  );
}

function EvaluationList() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const evaluations = useEvaluations();
  if (evaluations.isError) return <FormError>{errorText(evaluations.error)}</FormError>;
  if (!evaluations.data) return <ListCardSkeleton label={t("common.loading")} />;
  if (evaluations.data.length === 0) {
    return (
      <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
        {t("evaluation.empty")}
      </p>
    );
  }
  return (
    <ListCard>
      {evaluations.data.map((evaluation) => (
        <EvaluationRow key={evaluation.id} evaluation={evaluation} />
      ))}
    </ListCard>
  );
}

function EvaluationRow({ evaluation }: { evaluation: EvaluationResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <div className="relative flex items-center gap-4 px-4 py-2.5 text-sm hover:bg-foreground/4">
      <div className="flex min-w-0 flex-1 flex-col">
        <Link
          href={ROUTES.evaluation(evaluation.id)}
          className="truncate font-medium after:absolute after:inset-0"
        >
          {evaluation.app_name} · {evaluation.question_set_name}
        </Link>
        <span className="truncate text-xs text-muted">
          {[...new Set(evaluation.models)].join(", ")}
        </span>
      </div>
      <span className="hidden shrink-0 text-xs text-muted tabular-nums sm:block">
        {t("evaluation.progress", { done: evaluation.done, total: evaluation.answers })}
      </span>
      <Badge tone={STATUS_TONES[evaluation.status]}>
        {t(`evaluation.status.${evaluation.status}`)}
      </Badge>
      <span className="hidden w-40 shrink-0 text-right text-xs text-muted tabular-nums md:block">
        {format.dateTime(evaluation.created_at)}
      </span>
    </div>
  );
}
