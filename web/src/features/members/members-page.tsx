"use client";

import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { type MemberResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ConfirmButton, FormError, PageHeader, Panel, TableSkeleton } from "@/shared/ui";

import { AddMemberDialog } from "./add-member-dialog";
import { useMembers, useRemoveMember } from "./members-queries";

const OWNER = "owner";
const ADMIN = "admin";

export function MembersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const admin = useCurrentAdmin();
  const members = useMembers();
  const isOwner = admin.role === OWNER;
  /** The owner manages admins and members; admins manage members (spec P2-07). */
  const canRemove = (member: MemberResponse) =>
    member.role !== OWNER && (isOwner || member.role !== ADMIN);

  return (
    <>
      <PageHeader
        title={t("members.title")}
        description={isOwner ? t("members.description") : t("members.adminDescription")}
        actions={<AddMemberDialog canAddAdmins={isOwner} />}
      />
      <Panel title={t("members.listTitle")}>
        <FormError>{members.isError ? errorText(members.error) : null}</FormError>
        {!members.data && !members.isError ? (
          <TableSkeleton rows={2} columns={5} label={t("common.loading")} />
        ) : null}
        {members.data ? (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="text-muted">
                <tr>
                  <th className="py-2 pr-3 font-medium">{t("fields.name")}</th>
                  <th className="py-2 pr-3 font-medium">{t("fields.email")}</th>
                  <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("members.role")}</th>
                  <th className="py-2 pr-3 font-medium whitespace-nowrap">{t("members.joined")}</th>
                  <th className="w-28 py-2 text-right whitespace-nowrap">
                    <span className="sr-only">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody>
                {members.data.map((member) => (
                  <MemberRow
                    key={member.account_id}
                    member={member}
                    canRemove={canRemove(member)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        ) : null}
      </Panel>
    </>
  );
}

function MemberRow({ member, canRemove }: { member: MemberResponse; canRemove: boolean }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const remove = useRemoveMember();

  return (
    <tr className="border-t border-border">
      <td className="py-2 pr-3">{member.name}</td>
      <td className="py-2 pr-3">{member.email}</td>
      <td className="py-2 pr-3 whitespace-nowrap">
        {t(
          `members.${member.role === OWNER ? "owner" : member.role === ADMIN ? "admin" : "member"}`,
        )}
      </td>
      <td className="py-2 pr-3 tabular-nums whitespace-nowrap">
        {format.dateTime(member.joined_at)}
      </td>
      <td className="py-2 text-right whitespace-nowrap">
        {canRemove ? (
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
