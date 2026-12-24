"use client";

import type { ReactNode } from "react";
import { useTranslation } from "react-i18next";

import type { QuestionBody } from "@/shared/api";
import { Field, FieldControl, formText, TextareaField } from "@/shared/ui";

import { MAX_CRITERION } from "./evaluation-draft";

/** The API's limits. */
const MAX_QUESTION = 8_000;
const MAX_ANSWER = 20_000;

/** The texts of a question, for any form that writes one; read them back with `questionOf`. */
export function QuestionFields({
  question = "",
  expectedAnswer = "",
  criterion = "",
  answerHint,
  note,
}: {
  question?: string;
  expectedAnswer?: string;
  criterion?: string;
  answerHint: ReactNode;
  /** Shown under the question. */
  note?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-4">
      <TextareaField
        name="question"
        label={t("evaluation.sets.question")}
        description={note}
        defaultValue={question}
        required
        maxLength={MAX_QUESTION}
        rows={3}
      />
      <TextareaField
        name="expected_answer"
        label={t("evaluation.sets.expectedAnswer")}
        description={answerHint}
        defaultValue={expectedAnswer}
        maxLength={MAX_ANSWER}
        rows={6}
      />
      <Field
        label={t("evaluation.sets.criterion")}
        description={t("evaluation.sets.criterionHint")}
      >
        <FieldControl name="criterion" defaultValue={criterion} maxLength={MAX_CRITERION} />
      </Field>
    </div>
  );
}

export function questionOf(form: FormData): QuestionBody {
  return {
    question: formText(form, "question"),
    expected_answer: formText(form, "expected_answer") || null,
    criterion: formText(form, "criterion") || null,
  };
}
