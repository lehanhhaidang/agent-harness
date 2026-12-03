"use client";

import { useMemo } from "react";
import { useTranslation } from "react-i18next";

/** Date and number formatters for the active language. */
export function useFormat() {
  const { i18n } = useTranslation();
  const language = i18n.language;
  return useMemo(() => {
    const dateTime = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" });
    const day = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" });
    const number = new Intl.NumberFormat(language);
    return {
      dateTime: (iso: string) => dateTime.format(new Date(iso)),
      /** A calendar day (`YYYY-MM-DD`, UTC) from the usage statistics. */
      day: (isoDay: string) => day.format(new Date(`${isoDay}T00:00:00Z`)),
      number: (value: number) => number.format(value),
    };
  }, [language]);
}
