"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { type EvaluationDetailResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
  Breadcrumbs,
  Button,
  ConfirmButton,
  Disclosure,
  FormError,
  PageHeader,
  PanelSkeleton,
} from "@/shared/ui";

import { AnswerRows } from "./answer-rows";
import { CriteriaTable } from "./criteria-table";
import {
  isActive,
  useCancelEvaluation,
  useDeleteEvaluation,
  useEvaluation,
  useResumeEvaluation,
} from "./evaluation-queries";
import { QUIET_LINK_BUTTON_CLASS, STATUS_TONES, VARIANT_NAMES } from "./evaluation-style";
import { ScoreTable } from "./score-table";

/** One evaluation: how far it is, its scores, and every answer. */
export function EvaluationDetailPage({ evaluationId }: { evaluationId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const evaluation = useEvaluation(evaluationId);
  const name = evaluation.data
    ? `${evaluation.data.app_name} · ${evaluation.data.question_set_name}`
    : "…";
  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        backHref={ROUTES.evaluations}
        backLabel={t("evaluation.title")}
        items={[{ label: t("evaluation.title"), href: ROUTES.evaluations }, { label: name }]}
      />
      <FormError>{evaluation.isError ? errorText(evaluation.error) : null}</FormError>
      {!evaluation.data && !evaluation.isError ? <PanelSkeleton lines={4} /> : null}
      {evaluation.data ? <Result evaluation={evaluation.data} name={name} /> : null}
    </>
  );
}

function Result({ evaluation, name }: { evaluation: EvaluationDetailResponse; name: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const format = useFormat();
  const cancel = useCancelEvaluation();
  const resume = useResumeEvaluation();
  const remove = useDeleteEvaluation();
  const router = useRouter();
  const active = isActive(evaluation.status);
  const path = { evaluation_id: evaluation.id };
  const error = cancel.error ?? resume.error ?? remove.error;
  const busy = cancel.isPending || resume.isPending || remove.isPending;
  const unfinished = evaluation.done < evaluation.answers;

  return (
    <>
      <PageHeader
        title={
          <span className="flex flex-wrap items-center gap-3">
            {name}
            <Badge tone={STATUS_TONES[evaluation.status]}>
              {t(`evaluation.status.${evaluation.status}`)}
            </Badge>
          </span>
        }
        description={[
          t("evaluation.progress", { done: evaluation.done, total: evaluation.answers }),
          evaluation.failed > 0 ? t("evaluation.failed", { count: evaluation.failed }) : null,
          evaluation.judge
            ? t("evaluation.judgeUse", {
                model: evaluation.judge.model,
                calls: format.number(evaluation.judge_requests),
                tokens: format.number(
                  evaluation.judge_input_tokens + evaluation.judge_output_tokens,
                ),
              })
            : null,
        ]
          .filter(Boolean)
          .join(" · ")}
        actions={
          <>
            {active ? (
              <Button variant="secondary" disabled={busy} onClick={() => cancel.mutate({ path })}>
                {t("evaluation.stop")}
              </Button>
            ) : null}
            {!active && unfinished ? (
              <Button variant="secondary" disabled={busy} onClick={() => resume.mutate({ path })}>
                {t("evaluation.resume")}
              </Button>
            ) : null}
            <a
              href={`/console/api/evaluation/runs/${evaluation.id}/result`}
              download
              className={QUIET_LINK_BUTTON_CLASS}
            >
              {t("evaluation.download")}
            </a>
            {active ? null : (
              <ConfirmButton
                variant="ghost"
                disabled={busy}
                title={t("evaluation.deleteTitle")}
                description={t("evaluation.deleteHint")}
                confirmLabel={t("common.delete")}
                cancelLabel={t("common.cancel")}
                onConfirm={() =>
                  remove.mutate({ path }, { onSuccess: () => router.push(ROUTES.evaluations) })
                }
              >
                {t("common.delete")}
              </ConfirmButton>
            )}
          </>
        }
      />
      <FormError>{error ? errorText(error) : null}</FormError>
      <FormError>
        {evaluation.status === "failed" ? <FailureText code={evaluation.error_code} /> : null}
      </FormError>
      <ScoreTable evaluation={evaluation} />
      <CriteriaTable evaluation={evaluation} />
      <Prompts evaluation={evaluation} />
      <AnswerRows evaluation={evaluation} />
    </>
  );
}

function FailureText({ code }: { code: string | null }) {
  const { t, i18n } = useTranslation();
  const key = `evaluation.failures.${code}`;
  // The code comes from the server, so the key is only known at run time.
  return t(
    (i18n.exists(key)
      ? key
      : "evaluation.failures.internal_error") as "evaluation.failures.internal_error",
  );
}

function Prompts({ evaluation }: { evaluation: EvaluationDetailResponse }) {
  const { t } = useTranslation();
  const compares = evaluation.variants.length > 1;
  return (
    <Disclosure title={t("evaluation.result.prompts")}>
      <div className={compares ? "grid gap-4 md:grid-cols-2" : "grid gap-4"}>
        {evaluation.variants.map((variant, index) => (
          <div key={index} className="flex min-w-0 flex-col gap-1 text-sm">
            <span className="text-xs font-medium text-muted">
              {compares ? `${t("evaluation.variant", { name: VARIANT_NAMES[index] })} · ` : null}
              {variant.model.model}
            </span>
            <p className="break-words whitespace-pre-wrap">{variant.prompt}</p>
          </div>
        ))}
      </div>
      {evaluation.use_tools ? null : (
        <p className="text-xs text-muted">{t("evaluation.result.withoutTools")}</p>
      )}
    </Disclosure>
  );
}
