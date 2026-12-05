"use client";

import { useTranslation } from "react-i18next";

import { type DocumentResponse, type KnowledgeBaseResponse, useApiErrorText } from "@/shared/api";
import { CheckboxField, FormDialog, SkeletonLines } from "@/shared/ui";

import { useRoleOptions, useSetDocumentRoles } from "../knowledge-queries";

/**
 * Narrow who may read one document to some of the base's roles. None ticked: the document
 * follows the base.
 */
export function DocumentRolesDialog({
  kb,
  doc,
}: {
  kb: KnowledgeBaseResponse;
  doc: DocumentResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const options = useRoleOptions();
  const save = useSetDocumentRoles(kb.id);
  const baseRoles = new Set(kb.role_ids);
  const own = new Set(doc.role_ids);
  const roles = options.data?.filter((option) => baseRoles.has(option.id)) ?? [];

  return (
    <FormDialog
      label={
        doc.role_ids.length
          ? t("knowledge.documents.limited", { count: doc.role_ids.length })
          : t("knowledge.documents.inherits")
      }
      submitLabel={t("common.save")}
      variant="secondary"
      title={t("knowledge.documents.rolesTitle", { name: doc.name })}
      description={t("knowledge.documents.rolesHint")}
      cancelLabel={t("common.cancel")}
      error={save.isError ? errorText(save.error) : null}
      pending={save.isPending}
      onOpen={save.reset}
      onSubmit={(form, close) =>
        save.mutate(
          {
            path: { kb_id: kb.id, doc_id: doc.id },
            body: { role_ids: form.getAll("role_ids").map(String) },
          },
          { onSuccess: close },
        )
      }
    >
      {!options.data && !options.isError ? (
        <SkeletonLines rows={2} label={t("common.loading")} />
      ) : null}
      {options.data && roles.length === 0 ? (
        <p className="text-sm text-muted">{t("knowledge.documents.noBaseRoles")}</p>
      ) : null}
      {roles.map((role) => (
        <CheckboxField
          key={role.id}
          name="role_ids"
          value={role.id}
          label={`${role.app_name} · ${role.name}`}
          defaultChecked={own.has(role.id)}
        />
      ))}
    </FormDialog>
  );
}
