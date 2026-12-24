"use client";

import { useQuery } from "@tanstack/react-query";
import { useDeferredValue, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  listServiceChoicesOptions,
  type ServiceFieldResponse as ServiceField,
  useApiErrorText,
} from "@/shared/api";
import { Button, Disclosure, FormError, Input } from "@/shared/ui";

import { CredentialSetting } from "./http-settings";
import { ChoiceSetting, FlagSetting, Hint, TextSetting } from "./node-fields";
import type { SettingsProps } from "./node-settings";
import { SourceSetting } from "./path-fields";
import { fieldsOf, operationOf, withOperation } from "./service-config";

/** The form of a step for one outside service, drawn from what the API says the service can do (spec W11-01). */
export function ServiceSettings(props: SettingsProps) {
  const { t } = useTranslation();
  const { node, settings, issueOf, onChange } = props;
  const service = node.definition?.service;
  if (!service) return null;
  const operation = operationOf(service, settings);
  const fields = operation ? fieldsOf(operation, settings) : [];
  const basic = fields.filter((field) => !field.advanced);
  const advanced = fields.filter((field) => field.advanced);
  const control = (field: ServiceField) => (
    <ServiceFieldControl key={`${settings.operation}:${field.name}`} {...props} field={field} />
  );
  return (
    <>
      {service.credential === "none" ? null : (
        <CredentialSetting
          value={settings.credential_id}
          required={service.credential === "required"}
          issue={issueOf("credential_id")}
          onChange={(credential_id) => onChange({ ...settings, credential_id })}
        />
      )}
      {service.operations.length > 1 ? (
        <ChoiceSetting
          label={t("workflows.services.operation")}
          value={settings.operation}
          issue={issueOf("operation")}
          options={service.operations.map(({ name }) => ({
            value: name,
            label: t(`workflows.services.operations.${node.type}.${name}` as never, {
              defaultValue: name,
            }),
          }))}
          onChange={(name) => onChange(withOperation(service, settings, name))}
        />
      ) : null}
      <SourceSetting {...props} optional />
      {settings.source ? (
        <Hint>{t("workflows.services.perRow", { example: "{{item.name}}" })}</Hint>
      ) : null}
      {basic.map(control)}
      {advanced.length ? (
        <Disclosure variant="inline" title={t("workflows.services.options")}>
          <div className="flex flex-col gap-4">{advanced.map(control)}</div>
        </Disclosure>
      ) : null}
    </>
  );
}

function ServiceFieldControl({ field, ...props }: SettingsProps & { field: ServiceField }) {
  const { t, i18n } = useTranslation();
  const { node, settings, variables, issueOf } = props;
  const value = settings[field.name] ?? field.default;
  const onChange = (next: unknown) =>
    props.onChange({ ...settings, [field.name]: next === "" ? undefined : next });
  const label = t(`workflows.services.fields.${field.name}` as never, { defaultValue: field.name });
  const hintKey = `workflows.services.hints.${field.name}`;
  const kindHint = field.kind === "list" ? t("workflows.services.listHint") : undefined;
  const hint = i18n.exists(hintKey) ? t(hintKey as never) : kindHint;
  if (field.kind === "flag" && typeof value !== "string")
    return <FlagSetting label={label} hint={hint} value={value} onChange={onChange} />;
  if (field.kind === "choice" && !String(value ?? "").includes("{{"))
    return (
      <ChoiceSetting
        label={label}
        hint={hint}
        value={value}
        issue={issueOf(field.name)}
        options={field.choices.map((choice) => ({
          value: choice,
          label: t(`workflows.services.choices.${choice}` as never, { defaultValue: choice }),
        }))}
        onChange={onChange}
      />
    );
  const text =
    typeof value === "string" ? value : value === undefined || value === null ? "" : asText(value);
  return (
    <div className="flex flex-col gap-1.5">
      <TextSetting
        inputKey={`${node.key}:${settings.operation}:${field.name}`}
        label={label}
        hint={hint}
        value={text}
        variables={settings.source ? ["item", ...variables] : variables}
        multiline={field.kind === "long" || field.kind === "json"}
        issue={issueOf(field.name)}
        onChange={onChange}
      />
      {field.lookup ? (
        <Choices
          service={node.type}
          lookup={field.lookup}
          credential={settings.credential_id}
          onPick={(picked) =>
            onChange(field.kind === "list" && text.trim() ? `${text}, ${picked}` : picked)
          }
        />
      ) : null}
    </div>
  );
}

function asText(value: unknown): string {
  return Array.isArray(value) && value.every((item) => typeof item !== "object")
    ? value.join(", ")
    : JSON.stringify(value, null, 2);
}

/** Values the service itself offers, found by typing. The field takes any other text too. */
function Choices({
  service,
  lookup,
  credential,
  onPick,
}: {
  service: string;
  lookup: string;
  credential: unknown;
  onPick: (value: string) => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [asked, setAsked] = useState("");
  const q = useDeferredValue(asked);
  const found = useQuery({
    ...listServiceChoicesOptions({
      path: { service: service as never, lookup },
      query: { q, credential_id: typeof credential === "string" ? credential || null : null },
    }),
    enabled: open,
    retry: false,
    staleTime: 60_000,
  });
  if (!open)
    return (
      <div>
        <Button size="sm" variant="secondary" onClick={() => setOpen(true)}>
          {t("workflows.services.pick")}
        </Button>
      </div>
    );
  return (
    <div className="flex flex-col gap-2 rounded-control border border-border p-2">
      <div className="flex gap-2">
        <Input
          aria-label={t("workflows.services.search")}
          placeholder={t("workflows.services.search")}
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          onKeyDown={(event) => {
            if (event.key !== "Enter") return;
            event.preventDefault();
            setAsked(query);
          }}
        />
        <Button size="sm" variant="secondary" onClick={() => setAsked(query)}>
          {t("workflows.services.find")}
        </Button>
      </div>
      {found.isFetching ? <Hint>{t("common.loading")}</Hint> : null}
      <FormError>{found.isError ? errorText(found.error) : null}</FormError>
      {found.data?.length === 0 ? <Hint>{t("workflows.services.nothing")}</Hint> : null}
      <ul className="flex max-h-48 flex-col overflow-y-auto">
        {(found.data ?? []).map((choice) => (
          <li key={choice.value}>
            <Button
              variant="ghost"
              className="h-auto w-full justify-start px-2 py-1 text-left font-normal whitespace-normal"
              onClick={() => {
                onPick(choice.value);
                setOpen(false);
              }}
            >
              {choice.label}
            </Button>
          </li>
        ))}
      </ul>
    </div>
  );
}
