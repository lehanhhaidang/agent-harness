"use client";

import { useTranslation } from "react-i18next";

import { type AppResponse, useApiErrorText } from "@/shared/api";
import { FormError, Panel, TypeToConfirmButton } from "@/shared/ui";

import { useRotateSiteKey } from "./app-queries";

/** The values a host page needs to embed the widget, and site key rotation. */
export function WidgetAccessPanel({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const rotate = useRotateSiteKey();

  return (
    <Panel
      title={t("apps.widgetAccess")}
      description={t("apps.widgetAccessHint")}
      actions={
        <TypeToConfirmButton
          label={t("apps.rotate")}
          title={t("apps.rotateTitle")}
          description={t("apps.rotateDescription")}
          expectedText={app.name}
          promptLabel={t("common.confirmType", { name: app.name })}
          confirmLabel={t("apps.rotate")}
          cancelLabel={t("common.cancel")}
          disabled={rotate.isPending}
          onConfirm={() => rotate.mutate({ path: { app_id: app.id } })}
        />
      }
    >
      <dl className="grid gap-3 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="text-muted">{t("apps.code")}</dt>
        <dd className="font-mono break-all">{app.app_code}</dd>
        <dt className="text-muted">{t("apps.siteKey")}</dt>
        <dd className="font-mono break-all">{app.site_key}</dd>
      </dl>
      <FormError>{rotate.isError ? errorText(rotate.error) : null}</FormError>
    </Panel>
  );
}
