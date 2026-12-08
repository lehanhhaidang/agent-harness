"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  FormError,
  Input,
  Panel,
  SelectField,
} from "@/shared/ui";

import { useSetRoleMapping, useUpdateDeployment } from "./deployment-queries";
import { RoleSelect } from "./role-select";

type Props = { appId: string; deployment: DeploymentResponse };

/** Who may chat, and with which app role (spec P2-08 example 8, Identity & roles). */
export function IdentityTab({ appId, deployment }: Props) {
  if (deployment.kind === "standalone")
    return <StandaloneAccess appId={appId} deployment={deployment} />;
  return (
    <>
      {deployment.kind === "widget" ? (
        <AnonymousAccess appId={appId} deployment={deployment} />
      ) : null}
      {deployment.kind === "widget" ? <HostSignIn deployment={deployment} /> : null}
      <RoleMappingEditor appId={appId} deployment={deployment} />
    </>
  );
}

function AnonymousAccess({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };
  return (
    <Panel title={t("apps.anonymous")} description={t("apps.anonymousHint")}>
      <CheckboxField
        name="anonymous_enabled"
        label={t("apps.anonymousEnabled")}
        checked={deployment.anonymous_enabled}
        onCheckedChange={(checked) => update.mutate({ path, body: { anonymous_enabled: checked } })}
      />
      <RoleSelect
        appId={appId}
        name="anonymous_role_id"
        label={t("apps.anonymousRole")}
        description={t("apps.anonymousRoleHint")}
        value={deployment.anonymous_role_id}
        onChange={(roleId) => update.mutate({ path, body: { anonymous_role_id: roleId } })}
      />
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}

const JWT_FIELDS = ["jwks_url", "jwt_issuer", "jwt_audience", "roles_claim"] as const;

function HostSignIn({ deployment }: { deployment: DeploymentResponse }) {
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
            required={field === "roles_claim"}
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

type MappingRow = { external_role: string; role_id: string | null };

function RoleMappingEditor({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const save = useSetRoleMapping();
  const [mode, setMode] = useState(deployment.role_match_mode);
  const [rows, setRows] = useState<MappingRow[]>(
    deployment.role_mappings.map((entry) => ({
      external_role: entry.external_role,
      role_id: entry.role_id,
    })),
  );
  return (
    <Panel title={t("deployments.mappingTitle")} description={t("deployments.mappingHint")}>
      <SelectField
        name="role_match_mode"
        label={t("deployments.mappingMode")}
        value={mode}
        onValueChange={(next) => setMode(next === "explicit" ? "explicit" : "direct")}
        options={[
          { value: "direct", label: t("deployments.modeDirect") },
          { value: "explicit", label: t("deployments.modeExplicit") },
        ]}
      />
      {mode === "explicit" ? (
        <div className="flex flex-col gap-3">
          {rows.map((row, index) => (
            <div key={index} className="grid items-end gap-3 sm:grid-cols-[1fr_1fr_auto]">
              <label className="flex flex-col gap-1.5 text-sm font-medium">
                {t("deployments.externalRole")}
                <Input
                  value={row.external_role}
                  maxLength={128}
                  onChange={(event) =>
                    setRows(
                      rows.map((r, i) =>
                        i === index ? { ...r, external_role: event.target.value } : r,
                      ),
                    )
                  }
                />
              </label>
              <RoleSelect
                appId={appId}
                name={`mapping_${index}`}
                label={t("deployments.appRole")}
                value={row.role_id}
                allowNone={false}
                onChange={(roleId) =>
                  setRows(rows.map((r, i) => (i === index ? { ...r, role_id: roleId } : r)))
                }
              />
              <Button
                variant="secondary"
                onClick={() => setRows(rows.filter((_, i) => i !== index))}
              >
                {t("common.remove")}
              </Button>
            </div>
          ))}
          <div>
            <Button
              variant="secondary"
              onClick={() => setRows([...rows, { external_role: "", role_id: null }])}
            >
              {t("deployments.addMapping")}
            </Button>
          </div>
        </div>
      ) : null}
      <div>
        <Button
          disabled={save.isPending}
          onClick={() =>
            save.mutate({
              path: { deployment_id: deployment.id },
              body: {
                role_match_mode: mode,
                mappings:
                  mode === "explicit"
                    ? rows
                        .filter((row) => row.external_role.trim() && row.role_id)
                        .map((row) => ({
                          external_role: row.external_role,
                          role_id: row.role_id as string,
                        }))
                    : [],
              },
            })
          }
        >
          {t("common.save")}
        </Button>
      </div>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
    </Panel>
  );
}

function StandaloneAccess({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const update = useUpdateDeployment();
  const path = { deployment_id: deployment.id };
  const mode = deployment.anonymous_enabled ? "public" : "private";
  const mapped = (role: string) =>
    deployment.role_mappings.find((entry) => entry.external_role === role)?.role_id ?? null;
  return (
    <Panel title={t("apps.standaloneTitle")} description={t("apps.standaloneHint")}>
      <SelectField
        name="access_mode"
        label={t("apps.standaloneAccessMode")}
        value={mode}
        onValueChange={(next) =>
          update.mutate({ path, body: { access_mode: next === "public" ? "public" : "private" } })
        }
        options={[
          { value: "public", label: t("deployments.public") },
          { value: "private", label: t("deployments.private") },
        ]}
      />
      {mode === "public" ? (
        <RoleSelect
          appId={appId}
          name="visitor_role"
          label={t("apps.standaloneVisitorRole")}
          description={t("apps.standaloneVisitorRoleHint")}
          value={deployment.anonymous_role_id}
          onChange={(roleId) =>
            update.mutate({ path, body: { access_mode: "public", anonymous_role_id: roleId } })
          }
        />
      ) : (
        <div className="grid gap-4 sm:grid-cols-3">
          {(["owner", "admin", "member"] as const).map((role) => (
            <RoleSelect
              key={role}
              appId={appId}
              name={`${role}_role`}
              label={t(`deployments.workspaceRole.${role}`)}
              value={mapped(role)}
              onChange={(roleId) =>
                update.mutate({
                  path,
                  body: { access_mode: "private", [`${role}_role_id`]: roleId },
                })
              }
            />
          ))}
        </div>
      )}
      <FormError>{update.isError ? errorText(update.error) : null}</FormError>
    </Panel>
  );
}
