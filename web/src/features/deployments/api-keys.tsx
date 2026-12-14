"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type ApiKeyResponse, type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Button,
  CheckboxField,
  ConfirmButton,
  DialogClose,
  DialogContent,
  DialogRoot,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  Panel,
  SelectField,
} from "@/shared/ui";

import { CodeBlock } from "./code-block";
import { useApiKeys, useAppRoles, useCreateApiKey, useRevokeApiKey } from "./deployment-queries";

type Props = { appId: string; deployment: DeploymentResponse };

/** API keys of an `api` deployment (spec P2-08 example 9). */
export function ApiKeys({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const keys = useApiKeys(deployment.id);
  const revoke = useRevokeApiKey(deployment.id);
  return (
    <Panel
      layout="split"
      title={t("deployments.apiKeys")}
      description={t("deployments.apiKeysHint")}
      actions={<CreateApiKeyButton appId={appId} deployment={deployment} />}
    >
      {keys.data?.length === 0 ? (
        <p className="text-sm text-muted">{t("deployments.noApiKeys")}</p>
      ) : null}
      <ul className="flex flex-col divide-y divide-border text-sm">
        {keys.data?.map((key: ApiKeyResponse) => (
          <li key={key.id} className="flex items-center justify-between gap-3 py-2">
            <span className="flex min-w-0 flex-col">
              <span className="font-medium">{key.name}</span>
              <span className="text-xs text-muted">
                <span className="font-mono">{key.key_prefix}…</span> ·{" "}
                {t(`deployments.identityModes.${key.identity_mode}`)} ·{" "}
                {key.last_used_at
                  ? t("deployments.lastUsed", { when: format.dateTime(key.last_used_at) })
                  : t("deployments.neverUsed")}
              </span>
            </span>
            <ConfirmButton
              title={t("deployments.revokeTitle", { name: key.name })}
              description={t("deployments.revokeHint")}
              confirmLabel={t("deployments.revoke")}
              cancelLabel={t("common.cancel")}
              disabled={revoke.isPending}
              onConfirm={() =>
                revoke.mutate({ path: { deployment_id: deployment.id, key_id: key.id } })
              }
            >
              {t("deployments.revoke")}
            </ConfirmButton>
          </li>
        ))}
      </ul>
      <FormError>
        {revoke.isError ? errorText(revoke.error) : keys.isError ? errorText(keys.error) : null}
      </FormError>
    </Panel>
  );
}

function CreateApiKeyButton({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateApiKey(deployment.id);
  const roles = useAppRoles(appId);
  const [mode, setMode] = useState<"fixed_roles" | "verified_user">("fixed_roles");
  const [roleIds, setRoleIds] = useState<string[]>([]);
  const [secret, setSecret] = useState<string | null>(null);
  return (
    <>
      <FormDialog
        label={t("deployments.createApiKey")}
        title={t("deployments.createApiKey")}
        cancelLabel={t("common.cancel")}
        error={create.isError ? errorText(create.error) : null}
        pending={create.isPending}
        onOpen={() => {
          create.reset();
          setRoleIds([]);
        }}
        onSubmit={(form, close) =>
          create.mutate(
            {
              path: { deployment_id: deployment.id },
              body: {
                name: formText(form, "name").trim(),
                identity_mode: mode,
                role_ids: mode === "fixed_roles" ? roleIds : [],
              },
            },
            {
              onSuccess: (created) => {
                close();
                setSecret(created.secret);
              },
            },
          )
        }
      >
        <Field label={t("fields.name")}>
          <FieldControl name="name" required maxLength={128} />
        </Field>
        <SelectField
          name="identity_mode"
          label={t("deployments.identityMode")}
          value={mode}
          onValueChange={(next) =>
            setMode(next === "verified_user" ? "verified_user" : "fixed_roles")
          }
          options={[
            { value: "fixed_roles", label: t("deployments.identityModes.fixed_roles") },
            { value: "verified_user", label: t("deployments.identityModes.verified_user") },
          ]}
        />
        {mode === "fixed_roles" ? (
          <fieldset className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-medium">{t("deployments.keyRoles")}</legend>
            {roles.data?.map((role) => (
              <CheckboxField
                key={role.id}
                name={`role_${role.id}`}
                label={
                  role.published_version === null
                    ? t("deployments.roleUnpublished", { name: role.name })
                    : role.name
                }
                checked={roleIds.includes(role.id)}
                onCheckedChange={(checked) =>
                  setRoleIds(
                    checked ? [...roleIds, role.id] : roleIds.filter((id) => id !== role.id),
                  )
                }
              />
            ))}
          </fieldset>
        ) : (
          <p className="text-sm text-muted">{t("deployments.verifiedUserHint")}</p>
        )}
      </FormDialog>
      <DialogRoot open={secret !== null} onOpenChange={(open) => (open ? null : setSecret(null))}>
        <DialogContent
          title={t("deployments.secretTitle")}
          description={t("deployments.secretHint")}
        >
          {secret ? (
            <div className="flex flex-col gap-3">
              <CodeBlock title={t("deployments.apiKey")} code={secret} />
              <div className="flex justify-end">
                <DialogClose render={<Button />}>{t("deployments.storedIt")}</DialogClose>
              </div>
            </div>
          ) : null}
        </DialogContent>
      </DialogRoot>
    </>
  );
}
