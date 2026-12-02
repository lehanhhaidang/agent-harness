"use client";

import { useTranslation } from "react-i18next";

export function ConsoleHome() {
  const { t } = useTranslation();
  return (
    <main className="mx-auto flex max-w-3xl flex-col gap-2 p-8">
      <h1 className="text-2xl font-semibold">{t("console.title")}</h1>
      <p className="text-muted">{t("console.placeholder")}</p>
    </main>
  );
}
