"use client";

import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { apiErrorCode, useApiErrorText } from "@/shared/api";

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

/** Why a run was refused or a step failed, from an API error or `{ code }`. */
export function useRunErrorText(): (error: unknown) => string {
  const { t, i18n } = useTranslation();
  const errorText = useApiErrorText();
  return useCallback(
    (error: unknown) => {
      const code = apiErrorCode(error);
      const key = [`workflows.execution.errors.${code}`, `workflows.problemCodes.${code}`].find(
        (name) => i18n.exists(name),
      );
      // The code comes from the server, so the key is only known at run time.
      return key ? t(key as "errors.unknown") : errorText(error);
    },
    [t, i18n, errorText],
  );
}
