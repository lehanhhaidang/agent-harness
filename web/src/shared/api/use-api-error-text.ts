"use client";

import { useCallback } from "react";
import { useTranslation } from "react-i18next";

import { apiErrorCode } from "./api-error";

/**
 * Turns a failed request into a translated sentence: `errors.<code>` when the
 * locale knows the code, `errors.unknown` otherwise. Server messages are not
 * shown, since they are English only.
 */
export function useApiErrorText(): (error: unknown) => string {
  const { t, i18n } = useTranslation();
  return useCallback(
    (error: unknown) => {
      const key = `errors.${apiErrorCode(error) ?? "unknown"}`;
      // The code comes from the server, so the key is only known at run time.
      return i18n.exists(key) ? t(key as "errors.unknown") : t("errors.unknown");
    },
    [t, i18n],
  );
}
