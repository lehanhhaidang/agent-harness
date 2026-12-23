"use client";

import { Check, Circle } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import { cx, Field, FieldControl } from "@/shared/ui";

const MIN_LENGTH = 8;
const MAX_LENGTH = 128;

/** The rules the API enforces on every new password. */
const RULES = [
  { key: "length", pattern: new RegExp(`^.{${MIN_LENGTH},}$`, "u") },
  { key: "upper", pattern: /\p{Lu}/u },
  { key: "lower", pattern: /\p{Ll}/u },
  { key: "digit", pattern: /[0-9]/ },
] as const;

/** The same rules for the browser's own check, which keeps the form from being sent. */
const PATTERN = String.raw`(?=.*\p{Lu})(?=.*\p{Ll})(?=.*[0-9]).*`;

/** A field to choose a password. Each rule is ticked as soon as the typed text meets it. */
export function NewPasswordField({
  label,
  name = "password",
}: {
  label: ReactNode;
  name?: string;
}) {
  const { t } = useTranslation();
  const [typed, setTyped] = useState("");
  return (
    <Field
      label={label}
      description={
        <span className="grid grid-cols-2 gap-x-3 gap-y-1">
          {RULES.map(({ key, pattern }) => {
            const met = pattern.test(typed);
            const Icon = met ? Check : Circle;
            return (
              <span key={key} className={cx("flex items-center gap-1.5", met && "text-primary")}>
                <Icon aria-hidden="true" className="size-3 shrink-0" />
                {t(`fields.passwordRules.${key}`)}
                {met ? <span className="sr-only">{t("fields.passwordRules.met")}</span> : null}
              </span>
            );
          })}
        </span>
      }
    >
      <FieldControl
        name={name}
        type="password"
        autoComplete="new-password"
        required
        minLength={MIN_LENGTH}
        maxLength={MAX_LENGTH}
        pattern={PATTERN}
        title={t("fields.passwordHint")}
        onValueChange={setTyped}
      />
    </Field>
  );
}
