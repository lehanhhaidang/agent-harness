import { useTranslation } from "react-i18next";

import type { QuestionSetResponse } from "@/shared/api";

/** How many questions a set has, and how many of them can be compared or checked. */
export function useQuestionSetSize() {
  const { t } = useTranslation();
  return (set: QuestionSetResponse) =>
    [
      t("evaluation.sets.size", { count: set.questions }),
      t("evaluation.sets.withExpected", { count: set.with_expected_answer }),
      set.with_criterion > 0
        ? t("evaluation.sets.withCriterion", { count: set.with_criterion })
        : null,
    ]
      .filter(Boolean)
      .join(" · ");
}
