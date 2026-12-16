"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type DeploymentResponse,
  getAppOptions,
  listAppDeploymentsOptions,
  listProvidersOptions,
  type ModelChoiceBody,
  type RoleResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Button,
  ConfirmButton,
  Field,
  FieldControl,
  FormError,
  formText,
  Panel,
  TableSkeleton,
} from "@/shared/ui";

import { useAddRole, useDeleteRole, useRoles } from "./role-queries";

/** End-user roles of an app: each has its own prompt and may override the model. */
export function RoleList({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const roles = useRoles(appId);
  const context = useRoleContext(appId);

  return (
    <Panel title={t("roles.title")} description={t("roles.description")}>
      <FormError>{roles.isError ? errorText(roles.error) : null}</FormError>
      {!roles.data && !roles.isError ? (
        <TableSkeleton rows={2} columns={4} label={t("common.loading")} />
      ) : null}
      {roles.data?.length === 0 ? <p className="text-sm text-muted">{t("roles.empty")}</p> : null}
      {roles.data?.length ? (
        <div className="overflow-x-auto">
          <table className="w-full text-left text-sm">
            <thead className="text-muted">
              <tr>
                <th className="py-2 pr-3 font-medium">{t("fields.name")}</th>
                <th className="py-2 pr-3 font-medium">{t("roles.effectiveModel")}</th>
                <th className="py-2 pr-3 font-medium">{t("roles.usedBy")}</th>
                <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("roles.published")}</th>
                <th className="w-28 py-2 text-right whitespace-nowrap">
                  <span className="sr-only">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {roles.data.map((role) => (
                <RoleRow key={role.id} appId={appId} role={role} context={context} />
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <AddRoleForm appId={appId} />
    </Panel>
  );
}

type RoleContext = {
  appModel: ModelChoiceBody | undefined;
  configured: Set<string> | undefined;
  deployments: DeploymentResponse[] | undefined;
};

/** What the roles table needs beyond the roles: the app's model, connected providers, and deployments. */
function useRoleContext(appId: string): RoleContext {
  const app = useQuery(getAppOptions({ path: { app_id: appId } }));
  const providers = useQuery(listProvidersOptions());
  const deployments = useQuery(listAppDeploymentsOptions({ path: { app_id: appId } }));
  return {
    appModel: app.data?.model,
    configured: providers.data
      ? new Set(providers.data.filter((p) => p.configured).map((p) => p.name))
      : undefined,
    deployments: deployments.data,
  };
}

export function deploymentsUsingRole(
  roleId: string,
  deployments: DeploymentResponse[],
): DeploymentResponse[] {
  return deployments.filter(
    (deployment) =>
      deployment.anonymous_role_id === roleId ||
      deployment.role_mappings.some((entry) => entry.role_id === roleId),
  );
}

function EffectiveModel({ role, context }: { role: RoleResponse; context: RoleContext }) {
  const { t } = useTranslation();
  const own = role.model.provider && role.model.model ? role.model : null;
  const effective = own ?? context.appModel;
  if (!effective?.provider || !effective.model) {
    return <span className="text-warning">{t("roles.noModel")}</span>;
  }
  const label = `${effective.provider} / ${effective.model}`;
  const missing = context.configured && !context.configured.has(effective.provider);
  return (
    <span className={missing ? "text-warning" : undefined}>
      {own ? label : t("roles.appModelValue", { model: label })}
      {missing ? ` · ${t("roles.providerMissing")}` : ""}
    </span>
  );
}

function RoleRow({
  appId,
  role,
  context,
}: {
  appId: string;
  role: RoleResponse;
  context: RoleContext;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const remove = useDeleteRole(appId);
  const usedBy = context.deployments ? deploymentsUsingRole(role.id, context.deployments) : [];

  return (
    <tr className="border-t border-border transition-colors hover:bg-foreground/4">
      <td className="py-2.5 pr-3">
        <Link
          href={`/agents/${appId}/roles/${role.id}`}
          className="font-medium text-foreground transition-colors hover:text-primary"
        >
          {role.name}
        </Link>
      </td>
      <td className="py-2.5 pr-3">
        <EffectiveModel role={role} context={context} />
      </td>
      <td className="py-2.5 pr-3">
        {usedBy.length === 0 ? (
          <span className="text-muted">—</span>
        ) : (
          <div className="flex flex-wrap gap-1.5">
            {usedBy.map((deployment) => (
              <Link
                key={deployment.id}
                href={`/agents/${appId}/deployments/${deployment.id}`}
                className="inline-flex rounded bg-foreground/6 px-2 py-0.5 text-xs text-muted transition-colors hover:bg-foreground/10 hover:text-foreground"
              >
                {deployment.name}
              </Link>
            ))}
          </div>
        )}
      </td>
      <td className="py-2 pr-3 tabular-nums whitespace-nowrap">
        {role.published_version === null
          ? t("roles.notPublished")
          : t("roles.version", { version: role.published_version })}
      </td>
      <td className="py-2 text-right whitespace-nowrap">
        <ConfirmButton
          title={t("roles.deleteTitle", { name: role.name })}
          description={
            usedBy.length
              ? t("roles.deleteAffects", {
                  deployments: usedBy.map((deployment) => deployment.name).join(", "),
                })
              : t("roles.deleteDescription")
          }
          confirmLabel={t("common.delete")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() => remove.mutate({ path: { role_id: role.id } })}
        >
          {t("common.delete")}
        </ConfirmButton>
        <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      </td>
    </tr>
  );
}

/** Adds a role by name; its prompt is written on the role's page. */
export function AddRoleForm({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const add = useAddRole(appId);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const formElement = event.currentTarget;
    const name = formText(new FormData(formElement), "name").trim();
    add.mutate(
      { path: { app_id: appId }, body: { name } },
      { onSuccess: () => formElement.reset() },
    );
  }

  return (
    <form onSubmit={submit} className="flex flex-col gap-2">
      <div className="flex items-end gap-2">
        <Field label={t("roles.newRole")} className="flex-1">
          <FieldControl name="name" required maxLength={64} />
        </Field>
        <Button type="submit" variant="secondary" disabled={add.isPending}>
          {t("roles.add")}
        </Button>
      </div>
      <FormError>{add.isError ? errorText(add.error) : null}</FormError>
    </form>
  );
}
