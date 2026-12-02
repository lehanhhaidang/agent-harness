"use client";

import { useTranslation } from "react-i18next";

export function WidgetHome() {
  const { t } = useTranslation();
  return (
    <main className="flex h-dvh flex-col gap-2 p-4">
      <h1 className="text-lg font-semibold">{t("widget.title")}</h1>
      <p className="text-sm text-muted">{t("widget.placeholder")}</p>
    </main>
  );
}
