"use client";

import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { FormError, Panel, TypeToConfirmButton } from "@/shared/ui";

import { useRotateDeploymentSiteKey } from "./deployment-queries";

/** The widget's public code and site key, with rotation. */
export function SiteKey({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const rotate = useRotateDeploymentSiteKey();
  return (
    <Panel
      title={t("apps.widgetAccess")}
      description={t("apps.widgetAccessHint")}
      actions={
        <TypeToConfirmButton
          label={t("apps.rotate")}
          title={t("apps.rotateTitle")}
          description={t("apps.rotateDescription")}
          expectedText={deployment.name}
          promptLabel={t("common.confirmType", { name: deployment.name })}
          confirmLabel={t("apps.rotate")}
          cancelLabel={t("common.cancel")}
          disabled={rotate.isPending}
          onConfirm={() => rotate.mutate({ path: { deployment_id: deployment.id } })}
        />
      }
    >
      <dl className="grid gap-3 text-sm sm:grid-cols-[10rem_1fr]">
        <dt className="text-muted">{t("apps.code")}</dt>
        <dd className="font-mono break-all">{deployment.code}</dd>
        <dt className="text-muted">{t("apps.siteKey")}</dt>
        <dd className="font-mono break-all">{deployment.site_key}</dd>
      </dl>
      <FormError>{rotate.isError ? errorText(rotate.error) : null}</FormError>
    </Panel>
  );
}
