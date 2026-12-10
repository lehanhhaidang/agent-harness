"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import type { ApiAuthType, AuthRequest, AuthResponse } from "@/shared/api";
import { Field, FieldControl, formText, SelectField } from "@/shared/ui";

const KINDS = ["none", "api_key", "bearer", "basic"] as const;

/** How calls to an API sign in. A masked secret that is left as it is keeps the stored one. */
export function AuthFields({ auth }: { auth?: AuthResponse }) {
  const { t } = useTranslation();
  const [type, setType] = useState<ApiAuthType>(auth?.type ?? "none");
  const same = auth?.type === type;
  return (
    <>
      <SelectField
        name="auth_type"
        label={t("tools.auth.label")}
        value={type}
        onValueChange={(value) => setType(value as ApiAuthType)}
        options={KINDS.map((value) => ({ value, label: t(`tools.auth.kinds.${value}`) }))}
      />
      {type === "api_key" ? (
        <div className="grid gap-4 sm:grid-cols-2">
          <SelectField
            name="auth_location"
            label={t("tools.auth.location")}
            defaultValue={auth?.location ?? "header"}
            options={(["header", "query"] as const).map((value) => ({
              value,
              label: t(`tools.auth.locations.${value}`),
            }))}
          />
          <Field label={t("tools.auth.name")}>
            <FieldControl
              name="auth_name"
              required
              defaultValue={auth?.name}
              placeholder="X-Api-Key"
            />
          </Field>
        </div>
      ) : null}
      {type === "basic" ? (
        <Field label={t("tools.auth.username")}>
          <FieldControl name="auth_username" required defaultValue={auth?.username} />
        </Field>
      ) : null}
      {type !== "none" ? (
        <Field label={t(type === "basic" ? "fields.password" : "tools.auth.value")}>
          <FieldControl
            key={type}
            name="auth_value"
            type="password"
            required
            autoComplete="off"
            defaultValue={same ? auth?.value : ""}
          />
        </Field>
      ) : null}
    </>
  );
}

export function readAuth(form: FormData): AuthRequest {
  const type = formText(form, "auth_type") as ApiAuthType;
  if (type === "none") return { type };
  return {
    type,
    value: formText(form, "auth_value"),
    username: formText(form, "auth_username"),
    name: formText(form, "auth_name").trim(),
    location: type === "api_key" ? (formText(form, "auth_location") as "header" | "query") : null,
  };
}
