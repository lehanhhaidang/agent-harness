"use client";

import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { CheckboxField, Field, FieldControl, FormError, Panel, SelectField } from "@/shared/ui";

import { useUpdateDeployment } from "./deployment-queries";

/** Whether visitors who do not sign in may chat on a widget (spec P2-08 example 8). */
export function AnonymousAccess({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };
  return (
    <Panel layout="split" title={t("apps.anonymous")} description={t("apps.anonymousHint")}>
      <CheckboxField
        name="anonymous_enabled"
        label={t("apps.anonymousEnabled")}
        checked={deployment.anonymous_enabled}
        onCheckedChange={(checked) => update.mutate({ path, body: { anonymous_enabled: checked } })}
      />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

const JWT_FIELDS = ["jwks_url", "jwt_issuer", "jwt_audience"] as const;

/** JWT verification settings for signed-in host users. */
export function HostSignIn({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  return (
    <Panel title={t("apps.hostSignIn")} description={t("deployments.hostSignInHint")}>
      {JWT_FIELDS.map((field) => (
        <Field key={field} label={t(`deployments.fields.${field}`)}>
          <FieldControl
            name={field}
            defaultValue={deployment[field] ?? ""}
            onBlur={(event) => {
              const value = event.currentTarget.value.trim();
              if (value !== (deployment[field] ?? "")) {
                update.mutate({
                  path: { deployment_id: deployment.id },
                  body: { [field]: value || null },
                });
              }
            }}
          />
        </Field>
      ))}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

/** Public or private access to a standalone page: anyone, or the workspace's members. */
export function StandaloneAccess({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };
  const mode = deployment.anonymous_enabled ? "public" : "private";
  return (
    <Panel layout="split" title={t("apps.standaloneTitle")} description={t("apps.standaloneHint")}>
      <SelectField
        name="access_mode"
        label={t("apps.standaloneAccessMode")}
        description={mode === "public" ? t("deployments.publicHint") : t("deployments.privateHint")}
        value={mode}
        onValueChange={(next) =>
          update.mutate({ path, body: { access_mode: next === "public" ? "public" : "private" } })
        }
        options={[
          { value: "public", label: t("deployments.public") },
          { value: "private", label: t("deployments.private") },
        ]}
      />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}
