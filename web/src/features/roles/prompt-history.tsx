"use client";

import { useTranslation } from "react-i18next";

import {
  type PromptStateResponse,
  type PromptVersionResponse,
  useApiErrorText,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ConfirmButton, FormError, Panel } from "@/shared/ui";

import { useRollbackPrompt } from "./role-queries";

/** Published versions, newest first. Restoring copies a version into the draft. */
export function PromptHistory({
  appId,
  state,
  onRestored,
}: {
  appId: string;
  state: PromptStateResponse;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const rollback = useRollbackPrompt(appId);
  const versions = state.history.toSorted((a, b) => b.version - a.version);

  function restore(version: number) {
    rollback.mutate(
      { path: { role_id: state.role.id }, body: { version } },
      { onSuccess: onRestored },
    );
  }

  return (
    <Panel title={t("prompt.history")} description={t("prompt.historyHint")}>
      <FormError>{rollback.isError ? errorText(rollback.error) : null}</FormError>
      {versions.length === 0 ? <p className="text-sm text-muted">{t("prompt.noHistory")}</p> : null}
      <ul className="flex flex-col gap-2">
        {versions.map((version) => (
          <VersionItem
            key={version.version}
            version={version}
            live={version.version === state.published_version}
            disabled={rollback.isPending}
            onRestore={() => restore(version.version)}
          />
        ))}
      </ul>
    </Panel>
  );
}

function VersionItem({
  version,
  live,
  disabled,
  onRestore,
}: {
  version: PromptVersionResponse;
  live: boolean;
  disabled: boolean;
  onRestore: () => void;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  return (
    <li className="rounded-control border border-border p-3">
      <details>
        <summary className="flex cursor-pointer flex-wrap items-center gap-3 text-sm">
          <span className="font-medium">{t("roles.version", { version: version.version })}</span>
          <span className="text-muted">{format.dateTime(version.published_at)}</span>
          {live ? <span className="text-primary">{t("prompt.live")}</span> : null}
        </summary>
        <pre className="mt-3 max-h-80 overflow-auto rounded-control bg-background p-3 text-xs whitespace-pre-wrap">
          {version.content}
        </pre>
        <div className="mt-3 flex justify-end">
          <ConfirmButton
            variant="secondary"
            title={t("prompt.restoreTitle", { version: version.version })}
            description={t("prompt.restoreDescription")}
            confirmLabel={t("prompt.restore")}
            cancelLabel={t("common.cancel")}
            disabled={disabled}
            onConfirm={onRestore}
          >
            {t("prompt.restore")}
          </ConfirmButton>
        </div>
      </details>
    </li>
  );
}
