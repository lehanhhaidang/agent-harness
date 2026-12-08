"use client";

import { useQuery } from "@tanstack/react-query";
import Link from "next/link";
import { redirect } from "next/navigation";
import { useTranslation } from "react-i18next";

import { SignOutButton } from "@/features/session";
import {
  apiErrorCode,
  INVALID_SESSION,
  listMyChatPagesOptions,
  useApiErrorText,
} from "@/shared/api";
import { FormError, PageHeader, Panel, TableSkeleton } from "@/shared/ui";

/**
 * The landing page of `member` accounts (spec P2-07): the private standalone pages their workspace role may
 * open. Members never see the Admin UI; every console page sends them here.
 */
export function MyChatsPage() {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const pages = useQuery(listMyChatPagesOptions());

  if (pages.isError && apiErrorCode(pages.error) === INVALID_SESSION) {
    redirect(`/sign-in?next=${encodeURIComponent("/my-chats")}`);
  }

  return (
    <main className="mx-auto flex min-h-screen w-full max-w-2xl flex-col gap-6 p-6">
      <PageHeader
        title={t("myChats.title")}
        description={t("myChats.description")}
        actions={<SignOutButton />}
      />
      <Panel title={t("myChats.listTitle")}>
        <FormError>{pages.isError ? errorText(pages.error) : null}</FormError>
        {!pages.data && !pages.isError ? (
          <TableSkeleton rows={2} columns={1} label={t("common.loading")} />
        ) : null}
        {pages.data?.length === 0 ? (
          <p className="text-sm text-muted">{t("myChats.empty")}</p>
        ) : null}
        {pages.data && pages.data.length > 0 ? (
          <ul className="flex flex-col divide-y divide-border">
            {pages.data.map((page) => (
              <li key={page.code} className="py-3">
                <Link
                  href={`/s/${page.code}`}
                  className="font-medium text-primary underline-offset-2 hover:underline"
                >
                  {page.app_name}
                </Link>
                <p className="text-xs text-muted">{page.deployment_name}</p>
              </li>
            ))}
          </ul>
        ) : null}
      </Panel>
    </main>
  );
}
