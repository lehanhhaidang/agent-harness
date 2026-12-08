"use client";

import { useRouter } from "next/navigation";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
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

/** Name, on/off, history, widget origins, and delete (spec P2-08 example 8, Setup). */
export function SetupTab({
  appId,
  deployment,
  deletable,
}: {
  appId: string;
  deployment: DeploymentResponse;
  deletable: boolean;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const update = useUpdateDeployment();
  const remove = useDeleteDeployment();
  const path = { deployment_id: deployment.id };

  return (
    <>
      <Panel title={t("deployments.tabs.setup")}>
        <label className="flex items-center gap-3 text-sm font-medium">
          <Switch
            checked={deployment.enabled}
            disabled={update.isPending}
            onCheckedChange={(checked) => update.mutate({ path, body: { enabled: checked } })}
          />
          {t("deployments.enabledLabel")}
        </label>
        <Field label={t("fields.name")}>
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
        <CheckboxField
          name="history_enabled"
          label={t("apps.historyEnabled")}
          checked={deployment.history_enabled}
          onCheckedChange={(checked) => update.mutate({ path, body: { history_enabled: checked } })}
        />
        <FormError>{update.isError ? errorText(update.error) : null}</FormError>
      </Panel>
      {deletable ? (
        <Panel title={t("deployments.deleteTitle")} description={t("deployments.deleteHint")}>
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
                  { onSuccess: () => router.replace(`/apps/${appId}/deployments`) },
                )
              }
            />
          </div>
          <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
        </Panel>
      ) : null}
    </>
  );
}
