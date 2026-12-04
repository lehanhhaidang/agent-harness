"use client";

import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type KnowledgeBaseResponse, type RoleOptionResponse, useApiErrorText } from "@/shared/api";
import { Button, CheckboxField, FormError, Panel, useToast } from "@/shared/ui";

import { useRoleOptions, useSetKnowledgeBaseRoles } from "./knowledge-queries";

function byApp(options: RoleOptionResponse[]): [string, RoleOptionResponse[]][] {
  const groups = new Map<string, RoleOptionResponse[]>();
  for (const option of options)
    groups.set(option.app_name, [...(groups.get(option.app_name) ?? []), option]);
  return [...groups.entries()];
}

/** Which app roles may read the base. A new base grants nobody. */
export function RoleAccessPanel({ kb }: { kb: KnowledgeBaseResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const options = useRoleOptions();
  const save = useSetKnowledgeBaseRoles();
  const granted = new Set(kb.role_ids);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const roleIds = new FormData(event.currentTarget).getAll("role_ids").map(String);
    save.mutate(
      { path: { kb_id: kb.id }, body: { role_ids: roleIds } },
      { onSuccess: () => toast.add({ title: t("knowledge.saved") }) },
    );
  }

  return (
    <Panel title={t("knowledge.access")} description={t("knowledge.accessHint")}>
      <form onSubmit={submit} className="flex flex-col gap-4">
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
              />
            ))}
          </fieldset>
        ))}
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
