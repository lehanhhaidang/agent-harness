"use client";

import { useMemo } from "react";
import { useTranslation } from "react-i18next";

/** Date, number, and file size formatters for the active language. */
export function useFormat() {
  const { i18n } = useTranslation();
  const language = i18n.language;
  return useMemo(() => {
    const dateTime = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeStyle: "short" });
    const day = new Intl.DateTimeFormat(language, { dateStyle: "medium", timeZone: "UTC" });
    const number = new Intl.NumberFormat(language);
    const size = (unit: "byte" | "kilobyte" | "megabyte") =>
      new Intl.NumberFormat(language, { style: "unit", unit, maximumFractionDigits: 1 });
    const sizes = [size("byte"), size("kilobyte"), size("megabyte")] as const;
    return {
      dateTime: (iso: string) => dateTime.format(new Date(iso)),
      /** A calendar day (`YYYY-MM-DD`, UTC) from the usage statistics. */
      day: (isoDay: string) => day.format(new Date(`${isoDay}T00:00:00Z`)),
      number: (value: number) => number.format(value),
      /** A file size in B, kB, or MB (1024 based). */
      bytes: (value: number) => {
        const level = Math.min(2, Math.floor(Math.log(Math.max(value, 1)) / Math.log(1024))) as
          | 0
          | 1
          | 2;
        return sizes[level].format(value / 1024 ** level);
      },
    };
  }, [language]);
}
