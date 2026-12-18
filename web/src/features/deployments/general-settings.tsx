"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  Panel,
  Switch,
  TextareaField,
  TypeToConfirmButton,
} from "@/shared/ui";

import { useDeleteDeployment, useUpdateDeployment } from "./deployment-queries";

/** Name, on/off, and widget origins: what every deployment needs (spec P2-08 example 8). */
export function GeneralSettings({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };

  return (
    <Panel layout="split" title={t("deployments.sections.general")}>
      <label className="flex items-center gap-3 text-sm font-medium">
        <Switch
          checked={
            update.isPending
              ? (update.variables?.body.enabled ?? deployment.enabled)
              : deployment.enabled
          }
          onCheckedChange={(checked) => {
            if (!update.isPending) update.mutate({ path, body: { enabled: checked } });
          }}
        />
        {t("deployments.enabledLabel")}
      </label>
      <Field label={t("fields.name")} className="max-w-sm">
        <FieldControl
          name="deployment_name"
          required
          maxLength={128}
          defaultValue={deployment.name}
          onBlur={(event) => {
            const name = event.currentTarget.value.trim();
            if (name && name !== deployment.name) update.mutate({ path, body: { name } });
          }}
        />
      </Field>
      {deployment.kind === "widget" ? (
        <TextareaField
          name="allowed_origins"
          className="max-w-md"
          label={t("apps.allowedOrigins")}
          description={t("apps.allowedOriginsHint")}
          defaultValue={deployment.allowed_origins.join("\n")}
          placeholder="https://example.com"
          onBlur={(event) => {
            const origins = event.currentTarget.value
              .split("\n")
              .map((line) => line.trim())
              .filter(Boolean);
            if (origins.join("\n") !== deployment.allowed_origins.join("\n")) {
              update.mutate({ path, body: { allowed_origins: origins } });
            }
          }}
        />
      ) : null}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

/** Whether end users see their past chats; rarely changed, so it sits under Advanced. */
export function HistorySetting({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  return (
    <Panel layout="split" title={t("deployments.sections.history")}>
      <CheckboxField
        name="history_enabled"
        label={t("apps.historyEnabled")}
        checked={deployment.history_enabled}
        onCheckedChange={(checked) =>
          update.mutate({
            path: { deployment_id: deployment.id },
            body: { history_enabled: checked },
          })
        }
      />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

/** Deletes the deployment. */
export function DeleteDeployment({
  appId,
  deployment,
}: {
  appId: string;
  deployment: DeploymentResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const remove = useDeleteDeployment();
  const path = { deployment_id: deployment.id };
  return (
    <Panel
      layout="split"
      title={t("deployments.deleteTitle")}
      description={t("deployments.deleteHint")}
    >
      <div>
        <TypeToConfirmButton
          label={t("common.delete")}
          title={t("deployments.deleteConfirm", { name: deployment.name })}
          description={t("deployments.deleteHint")}
          expectedText={deployment.name}
          promptLabel={t("common.confirmType", { name: deployment.name })}
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() =>
            remove.mutate(
              { path },
              { onSuccess: () => router.replace(ROUTES.agentDeployments(appId)) },
            )
          }
        />
      </div>
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </Panel>
  );
}
