"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type EvaluationAnswerResponse,
  type EvaluationDetailResponse,
  type EvaluationRowResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Badge,
  Button,
  cx,
  Disclosure,
  FormError,
  ListCard,
  ListCardSkeleton,
  Panel,
} from "@/shared/ui";

import { isActive, ROWS_PER_PAGE, useEvaluationRows } from "./evaluation-queries";
import { scoreText, VARIANT_NAMES } from "./evaluation-style";

/** Each question with the answers it got; opening one shows the answers side by side and why they scored so. */
export function AnswerRows({ evaluation }: { evaluation: EvaluationDetailResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [page, setPage] = useState(0);
  const rows = useEvaluationRows(evaluation.id, page, isActive(evaluation.status));
  const questions = evaluation.answers / evaluation.variants.length;
  const last = Math.max(0, Math.ceil(questions / ROWS_PER_PAGE) - 1);

  return (
    <section className="flex flex-col gap-3">
      <h2 className="text-base font-semibold">{t("evaluation.result.questions")}</h2>
      <FormError>{rows.isError ? errorText(rows.error) : null}</FormError>
      {!rows.data && !rows.isError ? <ListCardSkeleton label={t("common.loading")} /> : null}
      {rows.data ? (
        <ListCard>
          {rows.data.map((row) => (
            <AnswerRow key={row.position} row={row} />
          ))}
        </ListCard>
      ) : null}
      {last > 0 ? (
        <div className="flex items-center justify-end gap-3 text-sm text-muted">
          <span className="tabular-nums">
            {t("evaluation.result.page", { page: page + 1, total: last + 1 })}
          </span>
          <Button
            size="sm"
            variant="secondary"
            disabled={page === 0}
            onClick={() => setPage(page - 1)}
          >
            {t("evaluation.result.previous")}
          </Button>
          <Button
            size="sm"
            variant="secondary"
            disabled={page >= last}
            onClick={() => setPage(page + 1)}
          >
            {t("evaluation.result.next")}
          </Button>
        </div>
      ) : null}
    </section>
  );
}

function AnswerRow({ row }: { row: EvaluationRowResponse }) {
  const { t, i18n } = useTranslation();
  const compares = row.answers.length > 1;
  return (
    <div className="px-4 pb-3 [&>div]:border-t-0">
      <Disclosure
        variant="inline"
        title={
          <span className="line-clamp-2 break-words">
            {row.position}. {row.question}
          </span>
        }
        description={row.answers
          .map((answer, index) => {
            const scores = Object.values(answer.scores);
            const text =
              answer.status === "done" && scores.length > 0
                ? scores.map((score) => scoreText(score, i18n.language)).join(" · ")
                : t(`evaluation.answerStatus.${answer.status}`);
            return compares ? `${VARIANT_NAMES[index]}: ${text}` : text;
          })
          .join("   ")}
      >
        {row.expected_answer ? (
          <Block title={t("evaluation.result.expected")} text={row.expected_answer} />
        ) : null}
        <div className={cx("grid gap-4", compares && "md:grid-cols-2")}>
          {row.answers.map((answer, index) => (
            <Answer
              key={index}
              answer={answer}
              name={compares ? VARIANT_NAMES[index] : undefined}
            />
          ))}
        </div>
      </Disclosure>
    </div>
  );
}

function Answer({ answer, name }: { answer: EvaluationAnswerResponse; name?: string }) {
  const { t, i18n } = useTranslation();
  const code = answer.error_code;
  const errorKey = `evaluation.answerErrors.${code}`;
  return (
    <Panel className="p-4!">
      {code ? (
        <p className="text-sm text-danger">
          {i18n.exists(errorKey)
            ? // The code comes from the server, so the key is only known at run time.
              t(errorKey as "evaluation.answerErrors.internal_error")
            : t("evaluation.answerFailed", { code })}
        </p>
      ) : null}
      <Block
        title={name ? t("evaluation.variant", { name }) : t("evaluation.result.answer")}
        text={answer.answer || "–"}
      />
      <div className="flex flex-wrap gap-1.5">
        {Object.entries(answer.scores).map(([metric, score]) => (
          <Badge key={metric}>
            {t(`evaluation.metrics.${metric as keyof EvaluationAnswerResponse["scores"]}.name`)}{" "}
            {scoreText(score, i18n.language)}
          </Badge>
        ))}
        {answer.problems.map(({ metric, problem }) => (
          <Badge key={metric} tone="warning">
            {t(`evaluation.metrics.${metric}.name`)}: {t(`evaluation.problems.${problem}`)}
          </Badge>
        ))}
      </div>
      {answer.tools.length > 0 ? (
        <p className="text-xs break-words text-muted">
          {t("evaluation.result.tools", { tools: answer.tools.join(", ") })}
        </p>
      ) : null}
      {answer.contexts.length > 0 ? (
        <Disclosure
          variant="inline"
          title={t("evaluation.result.contexts", { count: answer.contexts.length })}
        >
          <ol className="flex flex-col gap-3 text-xs text-muted">
            {answer.contexts.map((context, index) => (
              <li key={index} className="break-words whitespace-pre-wrap">
                {index + 1}. {context}
              </li>
            ))}
          </ol>
        </Disclosure>
      ) : null}
    </Panel>
  );
}

function Block({ title, text }: { title: string; text: string }) {
  return (
    <div className="flex flex-col gap-1 text-sm">
      <span className="text-xs font-medium text-muted">{title}</span>
      <p className="break-words whitespace-pre-wrap">{text}</p>
    </div>
  );
}
