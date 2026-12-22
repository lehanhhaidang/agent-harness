"use client";

import { useTranslation } from "react-i18next";

import type { Problem } from "./checks";

/** How a problem reads: its code's message, after the setting's name when it names one. */
export function useProblemText() {
  const { t } = useTranslation();
  return {
    message: (problem: Problem) =>
      t(
        [`workflows.execution.problems.${problem.code}`, `workflows.problemCodes.${problem.code}`],
        {
          defaultValue: problem.code,
        },
      ),
    setting: (problem: Problem) => {
      const name = problem.setting?.split(".").at(-1);
      return name ? t(`workflows.settingNames.${name}`, { defaultValue: name }) : null;
    },
  };
}
