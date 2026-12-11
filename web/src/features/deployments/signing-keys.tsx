"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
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
  TextareaField,
} from "@/shared/ui";

import { CodeBlock } from "./code-block";
import { useAddSigningKey, useDeleteSigningKey } from "./deployment-queries";
import { canGenerateKeys, generateSigningKeyPair } from "./key-pair";

/** Public keys that verify tokens signed by the host backend (spec P2-08 examples 8 and 9). */
export function SigningKeys({ deployment }: { deployment: DeploymentResponse }) {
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
