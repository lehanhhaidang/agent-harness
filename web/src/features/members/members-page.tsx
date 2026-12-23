"use client";

import { useTranslation } from "react-i18next";

import { useCurrentAdmin } from "@/features/session";
import { type MemberResponse, useApiErrorText } from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ConfirmButton, FormError, ListCard, PageHeader, TableSkeleton } from "@/shared/ui";

import { AddMemberDialog } from "./add-member-dialog";
import { useMembers, useRemoveMember } from "./members-queries";
import { ResetPasswordDialog } from "./reset-password-dialog";

const OWNER = "owner";
const ADMIN = "admin";

export function MembersPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const admin = useCurrentAdmin();
  const members = useMembers();
  const isOwner = admin.role === OWNER;
  /** The owner manages admins and members; admins manage members (spec P2-07). */
  const canManage = (member: MemberResponse) =>
    member.role !== OWNER && (isOwner || member.role !== ADMIN);

  return (
    <>
      <PageHeader
        title={t("members.title")}
        description={isOwner ? t("members.description") : t("members.adminDescription")}
        actions={<AddMemberDialog canAddAdmins={isOwner} />}
      />
      <FormError>{members.isError ? errorText(members.error) : null}</FormError>
      {!members.data && !members.isError ? (
        <ListCard className="px-4">
          <TableSkeleton rows={2} columns={5} label={t("common.loading")} />
        </ListCard>
      ) : null}
      {members.data ? (
        <ListCard>
          <div className="overflow-x-scroll">
            <table className="w-full text-left text-sm">
              <thead className="border-b border-border bg-background/40 text-xs text-muted">
                <tr>
                  <th className="px-4 py-2.5 font-medium">{t("fields.name")}</th>
                  <th className="px-4 py-2.5 font-medium">{t("fields.email")}</th>
                  <th className="px-4 py-2.5 font-medium whitespace-nowrap">{t("members.role")}</th>
                  <th className="px-4 py-2.5 font-medium whitespace-nowrap">
                    {t("members.joined")}
                  </th>
                  <th className="w-28 px-4 py-2.5 text-right whitespace-nowrap">
                    <span className="sr-only">{t("common.actions")}</span>
                  </th>
                </tr>
              </thead>
              <tbody className="divide-y divide-border">
                {members.data.map((member) => (
                  <MemberRow
                    key={member.account_id}
                    member={member}
                    canManage={canManage(member)}
                  />
                ))}
              </tbody>
            </table>
          </div>
        </ListCard>
      ) : null}
    </>
  );
}

function MemberRow({ member, canManage }: { member: MemberResponse; canManage: boolean }) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const remove = useRemoveMember();

  return (
    <tr className="transition-colors hover:bg-foreground/3">
      <td className="px-4 py-3 font-medium">{member.name}</td>
      <td className="px-4 py-3 text-muted">{member.email}</td>
      <td className="px-4 py-3 whitespace-nowrap">
        <span className="rounded bg-foreground/6 px-2 py-0.5 text-xs text-muted">
          {t(
            `members.${member.role === OWNER ? "owner" : member.role === ADMIN ? "admin" : "member"}`,
          )}
        </span>
      </td>
      <td className="px-4 py-3 text-xs text-muted tabular-nums whitespace-nowrap">
        {format.dateTime(member.joined_at)}
      </td>
      <td className="px-4 py-3 text-right whitespace-nowrap">
        {canManage ? (
          <div className="flex justify-end gap-2">
            <ResetPasswordDialog member={member} />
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
          </div>
        ) : null}
        <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      </td>
    </tr>
  );
}
