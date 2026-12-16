"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type ApiKeyResponse, type DeploymentResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import {
  Button,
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
import { useApiKeys, useCreateApiKey, useRevokeApiKey } from "./deployment-queries";

type Props = { deployment: DeploymentResponse };

/** API keys of an `api` deployment (spec P2-08 example 9). */
export function ApiKeys({ deployment }: Props) {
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
      actions={<CreateApiKeyButton deployment={deployment} />}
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

function CreateApiKeyButton({ deployment }: Props) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateApiKey(deployment.id);
  const [mode, setMode] = useState<"server_key" | "verified_user">("server_key");
  const [secret, setSecret] = useState<string | null>(null);
  return (
    <>
      <FormDialog
        label={t("deployments.createApiKey")}
        title={t("deployments.createApiKey")}
        cancelLabel={t("common.cancel")}
        error={create.isError ? errorText(create.error) : null}
        pending={create.isPending}
        onOpen={create.reset}
        onSubmit={(form, close) =>
          create.mutate(
            {
              path: { deployment_id: deployment.id },
              body: {
                name: formText(form, "name").trim(),
                identity_mode: mode,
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
            setMode(next === "verified_user" ? "verified_user" : "server_key")
          }
          options={[
            { value: "server_key", label: t("deployments.identityModes.server_key") },
            { value: "verified_user", label: t("deployments.identityModes.verified_user") },
          ]}
        />
        <p className="text-sm text-muted">
          {mode === "server_key"
            ? t("deployments.serverKeyHint")
            : t("deployments.verifiedUserHint")}
        </p>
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
