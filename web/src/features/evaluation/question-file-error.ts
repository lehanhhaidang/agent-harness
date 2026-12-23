"use client";

import { useTranslation } from "react-i18next";
import { z } from "zod";

import { useApiErrorText } from "@/shared/api";

const fileError = z.object({
  code: z.literal("invalid_question_file"),
  reason: z.enum([
    "unsupported_type",
    "too_large",
    "unreadable",
    "not_utf8",
    "no_question_column",
    "row_without_question",
    "row_too_long",
    "too_many_questions",
    "no_questions",
  ]),
  row: z.number().nullable(),
});

/** Like `useApiErrorText`, and says what to change in a question file that was refused. */
export function useQuestionFileErrorText(): (error: unknown) => string {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  return (error) => {
    const found = fileError.safeParse(error);
    return found.success
      ? t(`evaluation.sets.problems.${found.data.reason}`, { row: found.data.row ?? "" })
      : errorText(error);
  };
}
