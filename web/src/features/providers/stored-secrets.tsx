"use client";

import { type FormEvent, type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import type { FormFieldResponse } from "@/shared/api";

import { FIELD_TYPE } from "./credential-field";

type Stored = Record<string, string | null | undefined>;

/** The stored values of a declared form that `StoredSecrets` needs. */
export function storedSecrets(schema: FormFieldResponse[], stored: Stored | undefined) {
  const pick = (wanted: (field: FormFieldResponse) => boolean) =>
    Object.fromEntries(schema.filter(wanted).map((field) => [field.name, stored?.[field.name]]));
  return {
    addresses: pick((field) => field.is_address),
    secrets: pick((field) => field.type === FIELD_TYPE.secret),
  };
}

/**
 * Wraps the fields of a form. The server does not send a stored secret to a new address, so the masked
 * secrets are emptied while an address differs from the stored one, and come back when it is restored.
 * Only for convenience: the server refuses a masked secret for a new address in any case.
 */
export function StoredSecrets({
  addresses,
  secrets,
  children,
}: {
  addresses: Stored;
  secrets: Stored;
  children: ReactNode;
}) {
  const { t } = useTranslation();
  const [forgotten, setForgotten] = useState(false);

  function onInput(event: FormEvent<HTMLDivElement>) {
    const edited = event.target;
    if (!(edited instanceof HTMLInputElement) || !(edited.name in addresses)) return;
    const inputs = [...event.currentTarget.querySelectorAll("input")];
    const moved = inputs.some(
      (input) => input.name in addresses && input.value.trim() !== (addresses[input.name] ?? ""),
    );
    let emptied = false;
    for (const input of inputs) {
      const mask = secrets[input.name];
      if (!mask) continue;
      if (moved && input.value === mask) input.value = "";
      else if (!moved && input.value === "") input.value = mask;
      emptied ||= moved && input.value === "";
    }
    setForgotten(emptied);
  }

  return (
    <div className="flex flex-col gap-4" onInput={onInput}>
      {children}
      {forgotten ? (
        <p role="status" className="text-xs text-muted">
          {t("providers.secretForNewAddress")}
        </p>
      ) : null}
    </div>
  );
}
