"use client";

import { useEffect, useRef } from "react";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, type RoleOptionResponse, useApiErrorText } from "@/shared/api";
import { CheckboxField, FormError, Panel, SkeletonLines, useSaveIndicator } from "@/shared/ui";

import { CHECKBOX_DEBOUNCE_MS } from "./knowledge-constants";
import { useRoleOptions, useSetKnowledgeBaseRoles } from "./knowledge-queries";

function byApp(options: RoleOptionResponse[]): [string, RoleOptionResponse[]][] {
  const groups = new Map<string, RoleOptionResponse[]>();
  for (const option of options)
    groups.set(option.app_name, [...(groups.get(option.app_name) ?? []), option]);
  return [...groups.entries()];
}

function sameRoles(next: string[], current: string[]): boolean {
  const a = [...next].toSorted();
  const b = [...current].toSorted();
  return a.length === b.length && a.every((id, idx) => id === b[idx]);
}

/** Which app roles may read the base; changes save automatically when checkboxes are toggled. */
export function RoleAccessPanel({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const options = useRoleOptions();
  const save = useSetKnowledgeBaseRoles();
  const indicator = useSaveIndicator();
  const formRef = useRef<HTMLFormElement>(null);
  const debounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const granted = new Set(kb.role_ids);

  useEffect(
    () => () => {
      if (debounceRef.current !== null) clearTimeout(debounceRef.current);
    },
    [],
  );

  function scheduleSave() {
    if (debounceRef.current !== null) clearTimeout(debounceRef.current);
    debounceRef.current = setTimeout(() => {
      debounceRef.current = null;
      if (!formRef.current) return;
      const roleIds = new FormData(formRef.current).getAll("role_ids").map(String);
      if (sameRoles(roleIds, kb.role_ids)) return;
      indicator.markSaving();
      save.mutate(
        { path: { kb_id: kb.id }, body: { role_ids: roleIds } },
        { onSuccess: indicator.markSaved, onError: indicator.markIdle },
      );
    }, CHECKBOX_DEBOUNCE_MS);
  }

  return (
    <Panel
      title={t("knowledge.access")}
      description={t("knowledge.accessHint")}
      saveState={indicator.status}
      savingLabel={t("common.saving")}
      savedLabel={t("common.saved")}
    >
      <form
        ref={formRef}
        onSubmit={(event) => event.preventDefault()}
        className="flex flex-col gap-4"
      >
        {!options.data && !options.isError ? (
          <SkeletonLines rows={3} label={t("common.loading")} />
        ) : null}
        {options.data?.length === 0 ? (
          <p className="text-sm text-muted">{t("knowledge.noRoleOptions")}</p>
        ) : null}
        {byApp(options.data ?? []).map(([app, roles]) => (
          <fieldset key={app} className="flex flex-col gap-2">
            <legend className="mb-1 text-sm font-medium">{app}</legend>
            {roles.map((role) => (
              <CheckboxField
                key={role.id}
                name="role_ids"
                value={role.id}
                label={role.name}
                defaultChecked={granted.has(role.id)}
                onCheckedChange={scheduleSave}
              />
            ))}
          </fieldset>
        ))}
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
      </form>
    </Panel>
  );
}
