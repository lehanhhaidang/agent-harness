"use client";

import { useState, type FormEvent, type MouseEvent } from "react";
import { useTranslation } from "react-i18next";

import { CredentialField, readCredentialValues } from "@/features/providers";
import { type CodeSandboxResponse, useApiErrorText } from "@/shared/api";
import {
  Button,
  CheckboxField,
  Field,
  FieldControl,
  formChecked,
  FormError,
  formText,
  PageHeader,
  Panel,
  PanelSkeleton,
  SelectField,
  useToast,
} from "@/shared/ui";

import { useCheckCodeSandbox, useCodeSandbox, useSaveCodeSandbox } from "./tool-queries";

const LIMITS = ["timeout_seconds", "memory_mb", "output_chars"] as const;

/** Where Python written by a model runs, and how much it may use. */
export function CodeSandboxPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const sandbox = useCodeSandbox();
  return (
    <>
      <PageHeader title={t("tools.tabs.sandbox")} description={t("tools.sandbox.description")} />
      <FormError>{sandbox.isError ? errorText(sandbox.error) : null}</FormError>
      {!sandbox.data && !sandbox.isError ? <PanelSkeleton label={t("common.loading")} /> : null}
      {sandbox.data ? <SandboxForm sandbox={sandbox.data} /> : null}
    </>
  );
}

function SandboxForm({ sandbox }: { sandbox: CodeSandboxResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSaveCodeSandbox();
  const check = useCheckCodeSandbox();
  const [name, setName] = useState(sandbox.provider);
  const provider = sandbox.providers.find((candidate) => candidate.name === name);
  const schema = provider?.credential_schema ?? [];
  const credentials = (form: FormData) =>
    schema.length ? readCredentialValues(form, schema) : undefined;

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const form = new FormData(event.currentTarget);
    const limit = (key: (typeof LIMITS)[number]) =>
      form.has(key) ? Number(formText(form, key)) : sandbox.limits[key];
    save.mutate(
      {
        body: {
          provider: name,
          limits: {
            timeout_seconds: limit("timeout_seconds"),
            memory_mb: limit("memory_mb"),
            output_chars: limit("output_chars"),
          },
          internet_access: formChecked(form, "internet_access"),
          credentials: credentials(form),
        },
      },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  function test(event: MouseEvent<HTMLButtonElement>) {
    const form = event.currentTarget.form;
    if (!form?.reportValidity()) return;
    check.mutate({ body: { provider: name, credentials: credentials(new FormData(form)) } });
  }

  return (
    <Panel>
      <form onSubmit={submit} className="flex flex-col gap-4">
        <SelectField
          label={t("tools.sandbox.provider")}
          description={provider?.description}
          value={name}
          onValueChange={(next) => {
            setName(next);
            check.reset();
          }}
          options={sandbox.providers.map((option) => ({
            value: option.name,
            label: option.label,
          }))}
        />
        {schema.map((field) => (
          <CredentialField
            key={`${name}:${field.name}`}
            field={field}
            value={provider?.credentials[field.name]}
          />
        ))}
        <div className="grid gap-4 sm:grid-cols-3">
          {LIMITS.filter((key) => key !== "memory_mb" || provider?.limits_memory).map((key) => (
            <Field
              key={key}
              label={t(`tools.sandbox.${key}`)}
              description={t("tools.upTo", { value: sandbox.ceilings[key] })}
            >
              <FieldControl
                name={key}
                type="number"
                min={1}
                max={sandbox.ceilings[key]}
                required
                defaultValue={sandbox.limits[key]}
              />
            </Field>
          ))}
        </div>
        {provider?.supports_internet ? (
          <CheckboxField
            name="internet_access"
            label={t("tools.sandbox.internet")}
            defaultChecked={sandbox.internet_access}
          />
        ) : null}
        <FormError>{check.isError ? errorText(check.error) : null}</FormError>
        <FormError>{check.data && !check.data.ok ? t("tools.checkFailed") : null}</FormError>
        {check.data?.ok ? (
          <p role="status" className="text-sm text-success">
            {t("tools.checkOk")}
          </p>
        ) : null}
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end gap-2">
          <Button variant="secondary" disabled={check.isPending} onClick={test}>
            {t("tools.check")}
          </Button>
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
