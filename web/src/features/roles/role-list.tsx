"use client";

import Link from "next/link";
import type { FormEvent } from "react";
import { useTranslation } from "react-i18next";

import { type RoleResponse, useApiErrorText } from "@/shared/api";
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
                <th className="py-2 pr-3 font-medium">{t("roles.model")}</th>
                <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("roles.published")}</th>
                <th className="w-28 py-2 text-right whitespace-nowrap">
                  <span className="sr-only">{t("common.actions")}</span>
                </th>
              </tr>
            </thead>
            <tbody>
              {roles.data.map((role) => (
                <RoleRow key={role.id} appId={appId} role={role} />
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
      <AddRoleForm appId={appId} />
    </Panel>
  );
}

function RoleRow({ appId, role }: { appId: string; role: RoleResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const remove = useDeleteRole(appId);
  const model = role.model.provider ? `${role.model.provider} / ${role.model.model ?? ""}` : null;

  return (
    <tr className="border-t border-border">
      <td className="py-2 pr-3">
        <Link
          href={`/apps/${appId}/roles/${role.id}`}
          className="font-medium text-primary hover:underline"
        >
          {role.name}
        </Link>
      </td>
      <td className="py-2 pr-3">{model ?? t("roles.appModel")}</td>
      <td className="py-2 pr-3 tabular-nums whitespace-nowrap">
        {role.published_version === null
          ? t("roles.notPublished")
          : t("roles.version", { version: role.published_version })}
      </td>
      <td className="py-2 text-right whitespace-nowrap">
        <ConfirmButton
          title={t("roles.deleteTitle", { name: role.name })}
          description={t("roles.deleteDescription")}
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

function AddRoleForm({ appId }: { appId: string }) {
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
