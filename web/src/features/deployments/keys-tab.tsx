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
  TextareaField,
  TypeToConfirmButton,
} from "@/shared/ui";

import { CodeBlock } from "./code-block";
import {
  useAddSigningKey,
  useApiKeys,
  useAppRoles,
  useCreateApiKey,
  useDeleteSigningKey,
  useRevokeApiKey,
  useRotateDeploymentSiteKey,
} from "./deployment-queries";
import { canGenerateKeys, generateSigningKeyPair } from "./key-pair";

type Props = { appId: string; deployment: DeploymentResponse };

/** Signing keys, API keys, and the site key (spec P2-08 examples 8 and 9, Keys). */
export function KeysTab({ appId, deployment }: Props) {
  return (
    <>
      <SigningKeys deployment={deployment} />
      {deployment.kind === "api" ? <ApiKeys appId={appId} deployment={deployment} /> : null}
      {deployment.kind === "widget" ? <SiteKey deployment={deployment} /> : null}
    </>
  );
}

function SigningKeys({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const remove = useDeleteSigningKey();
  return (
    <Panel
      title={t("deployments.signingKeys")}
      description={t("deployments.signingKeysHint")}
      actions={
        <div className="flex gap-2">
          <GenerateKeyPairButton deployment={deployment} />
          <AddPublicKeyButton deployment={deployment} />
        </div>
      }
    >
      {deployment.signing_keys.length === 0 ? (
        <p className="text-sm text-muted">{t("deployments.noSigningKeys")}</p>
      ) : (
        <ul className="flex flex-col divide-y divide-border text-sm">
          {deployment.signing_keys.map((key) => (
            <li key={key.id} className="flex items-center justify-between gap-3 py-2">
              <span className="flex min-w-0 flex-col">
                <span className="font-medium">{key.label}</span>
                <span className="font-mono text-xs text-muted">
                  {key.kid} · {format.dateTime(key.created_at)}
                </span>
              </span>
              <ConfirmButton
                title={t("deployments.deleteKeyTitle", { name: key.label })}
                description={t("deployments.deleteKeyHint")}
                confirmLabel={t("common.delete")}
                cancelLabel={t("common.cancel")}
                disabled={remove.isPending}
                onConfirm={() =>
                  remove.mutate({ path: { deployment_id: deployment.id, key_id: key.id } })
                }
              >
                {t("common.delete")}
              </ConfirmButton>
            </li>
          ))}
        </ul>
      )}
      <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
    </Panel>
  );
}

function GenerateKeyPairButton({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const add = useAddSigningKey();
  const [shown, setShown] = useState<{ kid: string; pem: string } | null>(null);
  const supported = canGenerateKeys();

  return (
    <>
      <FormDialog
        label={t("deployments.generateKey")}
        title={t("deployments.generateKeyTitle")}
        description={
          supported ? t("deployments.generateKeyHint") : t("deployments.insecureContext")
        }
        cancelLabel={t("common.cancel")}
        submitLabel={t("deployments.generate")}
        error={add.isError ? errorText(add.error) : null}
        pending={add.isPending || !supported}
        onOpen={add.reset}
        onSubmit={(form, close) => {
          void generateSigningKeyPair().then(({ publicJwk, privatePem }) =>
            add.mutate(
              {
                path: { deployment_id: deployment.id },
                body: { label: formText(form, "label").trim(), public_jwk: publicJwk },
              },
              {
                onSuccess: (key) => {
                  close();
                  setShown({ kid: key.kid, pem: privatePem });
                },
              },
            ),
          );
        }}
      >
        <Field label={t("deployments.keyLabel")}>
          <FieldControl name="label" required maxLength={128} />
        </Field>
      </FormDialog>
      <DialogRoot open={shown !== null} onOpenChange={(open) => (open ? null : setShown(null))}>
        <DialogContent
          title={t("deployments.privateKeyTitle")}
          description={t("deployments.privateKeyHint")}
        >
          {shown ? (
            <div className="flex flex-col gap-3">
              <p className="text-sm">
                {t("deployments.kid")}: <span className="font-mono">{shown.kid}</span>
              </p>
              <CodeBlock title={t("deployments.privateKey")} code={shown.pem} />
              <div className="flex justify-end gap-2">
                <a
                  className="inline-flex items-center rounded-control border border-border px-3 py-1.5 text-sm font-medium"
                  href={`data:application/x-pem-file;charset=utf-8,${encodeURIComponent(shown.pem)}`}
                  download={`${shown.kid}.pem`}
                >
                  {t("deployments.downloadPem")}
                </a>
                <DialogClose render={<Button />}>{t("deployments.storedIt")}</DialogClose>
              </div>
            </div>
          ) : null}
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function AddPublicKeyButton({ deployment }: { deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const add = useAddSigningKey();
  const [parseError, setParseError] = useState<string | null>(null);
  return (
    <FormDialog
      label={t("deployments.addPublicKey")}
      title={t("deployments.addPublicKey")}
      description={t("deployments.addPublicKeyHint")}
      cancelLabel={t("common.cancel")}
      error={parseError ?? (add.isError ? errorText(add.error) : null)}
      pending={add.isPending}
      onOpen={() => {
        add.reset();
        setParseError(null);
      }}
      onSubmit={(form, close) => {
        let jwk: Record<string, unknown>;
        try {
          jwk = JSON.parse(formText(form, "public_jwk")) as Record<string, unknown>;
        } catch {
          setParseError(t("deployments.invalidJson"));
          return;
        }
        add.mutate(
          {
            path: { deployment_id: deployment.id },
            body: { label: formText(form, "label").trim(), public_jwk: jwk },
          },
          { onSuccess: close },
        );
      }}
    >
      <Field label={t("deployments.keyLabel")}>
        <FieldControl name="label" required maxLength={128} />
      </Field>
      <TextareaField
        name="public_jwk"
        label={t("deployments.publicJwk")}
        placeholder='{"kty":"EC","crv":"P-256",…}'
      />
    </FormDialog>
  );
}

function ApiKeys({ appId, deployment }: Props) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const keys = useApiKeys(deployment.id);
  const revoke = useRevokeApiKey(deployment.id);
  return (
    <Panel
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

function SiteKey({ deployment }: { deployment: DeploymentResponse }) {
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
