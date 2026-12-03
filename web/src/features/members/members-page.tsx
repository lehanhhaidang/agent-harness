"use client";

import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { type MemberResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ConfirmButton, FormError, PageHeader, Panel } from "@/shared/ui";

import { AddAdminDialog } from "./add-admin-dialog";
import { useMembers, useRemoveAdmin } from "./members-queries";

const OWNER = "owner";

export function MembersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const admin = useCurrentAdmin();
  const members = useMembers();
  const isOwner = admin.role === OWNER;

  return (
    <>
      <PageHeader
        title={t("members.title")}
        description={isOwner ? t("members.description") : t("members.ownerOnly")}
        actions={isOwner ? <AddAdminDialog /> : null}
      />
      <Panel title={t("members.listTitle")}>
        <FormError>{members.isError ? errorText(members.error) : null}</FormError>
        <table className="w-full text-left text-sm">
          <thead className="text-muted">
            <tr>
              <th className="py-2 font-medium">{t("fields.name")}</th>
              <th className="py-2 font-medium">{t("fields.email")}</th>
              <th className="py-2 font-medium">{t("members.role")}</th>
              <th className="py-2 font-medium">{t("members.joined")}</th>
              <th className="py-2">
                <span className="sr-only">{t("common.actions")}</span>
              </th>
            </tr>
          </thead>
          <tbody>
            {members.data?.map((member) => (
              <MemberRow key={member.account_id} member={member} canRemove={isOwner} />
            ))}
          </tbody>
        </table>
      </Panel>
    </>
  );
}

function MemberRow({ member, canRemove }: { member: MemberResponse; canRemove: boolean }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const remove = useRemoveAdmin();
  const isOwnerRow = member.role === OWNER;

  return (
    <tr className="border-t border-border">
      <td className="py-2">{member.name}</td>
      <td className="py-2">{member.email}</td>
      <td className="py-2">{isOwnerRow ? t("members.owner") : t("members.admin")}</td>
      <td className="py-2">{format.dateTime(member.joined_at)}</td>
      <td className="py-2 text-right">
        {canRemove && !isOwnerRow ? (
          <ConfirmButton
            title={t("members.removeTitle", { name: member.name })}
            description={t("members.removeDescription")}
            confirmLabel={t("common.remove")}
            cancelLabel={t("common.cancel")}
            disabled={remove.isPending}
            onConfirm={() => remove.mutate({ path: { account_id: member.account_id } })}
          >
            {t("common.remove")}
          </ConfirmButton>
        ) : null}
        <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      </td>
    </tr>
  );
}
