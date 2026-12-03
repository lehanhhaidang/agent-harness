"use client";

import { useTranslation } from "react-i18next";

/**
 * Variables the backend fills into a prompt (`prompt_variables` in the chat
 * service). The name and email come from the host token, so anonymous
 * visitors have only the role; a missing variable renders empty.
 */
const VARIABLES = [
  { name: "user.role", signedInOnly: false },
  { name: "user.id", signedInOnly: true },
  { name: "user.name", signedInOnly: true },
  { name: "user.email", signedInOnly: true },
] as const;

export function PromptVariables() {
  const { t } = useTranslation();
  return (
    <div className="flex flex-col gap-1 text-xs text-muted">
      <p>{t("prompt.variables")}</p>
      <ul className="flex flex-wrap gap-2">
        {VARIABLES.map((variable) => (
          <li key={variable.name}>
            <code className="rounded-control bg-background px-1.5 py-0.5 text-foreground">
              {`{{${variable.name}}}`}
            </code>
            {variable.signedInOnly ? " *" : null}
          </li>
        ))}
      </ul>
      <p>{t("prompt.variablesSignedIn")}</p>
    </div>
  );
}
