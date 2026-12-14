"use client";

import { useQuery } from "@tanstack/react-query";
import { ArrowRight } from "lucide-react";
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
import { FormError, ListCard, ListCardSkeleton, PageHeader } from "@/shared/ui";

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
      <FormError>{pages.isError ? errorText(pages.error) : null}</FormError>
      {!pages.data && !pages.isError ? (
        <ListCardSkeleton rows={2} dot={false} pill={false} label={t("common.loading")} />
      ) : null}
      {pages.data?.length === 0 ? (
        <p className="rounded-panel border border-border bg-surface px-4 py-8 text-center text-sm text-muted">
          {t("myChats.empty")}
        </p>
      ) : null}
      {pages.data && pages.data.length > 0 ? (
        <ListCard>
          {pages.data.map((page) => (
            <Link
              key={page.code}
              href={`/s/${page.code}`}
              className="group flex items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/4"
            >
              <div className="min-w-0">
                <div className="truncate text-sm font-medium text-foreground">{page.app_name}</div>
                <p className="truncate text-xs text-muted">{page.deployment_name}</p>
              </div>
              <ArrowRight
                size={15}
                aria-hidden="true"
                className="shrink-0 text-muted transition-transform duration-150 group-hover:translate-x-0.5 group-hover:text-foreground motion-reduce:transition-none"
              />
            </Link>
          ))}
        </ListCard>
      ) : null}
    </main>
  );
}
