"use client";

import { hashKey, useQueryClient } from "@tanstack/react-query";
import { redirect } from "next/navigation";
import { createContext, use, useEffect, type ReactNode } from "react";
import { useTranslation } from "react-i18next";

import {
  apiErrorCode,
  getMeQueryKey,
  INVALID_SESSION,
  type MeResponse,
  useApiErrorText,
} from "@/shared/api";
import { Button, ListCardSkeleton, Skeleton } from "@/shared/ui";

import { useMe, useSetupStatus } from "./session-queries";

const MEMBER = "member";

const CurrentAdmin = createContext<MeResponse | null>(null);

/** The signed-in admin. Only valid below `SessionGuard`. */
export function useCurrentAdmin(): MeResponse {
  const admin = use(CurrentAdmin);
  if (!admin) throw new Error("useCurrentAdmin must be used below SessionGuard");
  return admin;
}

/**
 * Renders its children only for a signed-in admin. Sends the browser to setup
 * while the instance has no owner, and to sign-in without a valid session.
 */
export function SessionGuard({ children }: { children: ReactNode }) {
  const setup = useSetupStatus();
  const me = useMe();
  useSessionExpiry();

  if (setup.data?.done === false) redirect("/setup");
  if (me.isError && apiErrorCode(me.error) === INVALID_SESSION) redirect("/sign-in");
  if (me.isError) return <GuardError error={me.error} onRetry={() => void me.refetch()} />;
  if (!me.data) return <GuardLoading />;
  // Members only chat on private standalone pages; the Admin UI is not theirs (spec P2-07).
  if (me.data.role === MEMBER) redirect("/my-chats");
  return <CurrentAdmin value={me.data}>{children}</CurrentAdmin>;
}

/**
 * When any request reports an expired session (the transport already tried to
 * refresh it), re-check the session so the guard can send the admin to sign-in.
 */
function useSessionExpiry() {
  const queryClient = useQueryClient();
  useEffect(() => {
    const recheck = (error: unknown) => {
      if (apiErrorCode(error) !== INVALID_SESSION) return;
      void queryClient.invalidateQueries({ queryKey: getMeQueryKey() });
    };
    const stopQueries = queryClient.getQueryCache().subscribe((event) => {
      const fromMe = event.query.queryHash === hashKey(getMeQueryKey());
      if (event.type === "updated" && event.action.type === "error" && !fromMe) {
        recheck(event.action.error);
      }
    });
    const stopMutations = queryClient.getMutationCache().subscribe((event) => {
      if (event.type === "updated" && event.action.type === "error") recheck(event.action.error);
    });
    return () => {
      stopQueries();
      stopMutations();
    };
  }, [queryClient]);
}

function GuardLoading() {
  const { t } = useTranslation();
  return (
    <div
      role="status"
      aria-label={t("common.loading")}
      className="skeleton-reveal flex min-h-screen flex-col md:flex-row"
    >
      <aside className="hidden shrink-0 flex-col justify-between border-r border-border bg-surface p-3 md:flex md:h-screen md:w-[220px]">
        <div className="flex flex-col gap-4">
          <div className="flex items-center justify-between px-1.5">
            <Skeleton className="h-5 w-28" />
            <Skeleton className="size-6" />
          </div>
          <div className="flex flex-col gap-1.5">
            {[0, 1, 2, 3, 4, 5, 6].map((i) => (
              <div key={i} className="flex items-center gap-2.5 px-2 py-1.5">
                <Skeleton className="size-4 shrink-0 rounded" />
                <Skeleton className={i % 2 === 0 ? "h-4 w-24" : "h-4 w-20"} />
              </div>
            ))}
          </div>
        </div>
        <div className="flex items-center justify-between border-t border-border pt-3">
          <Skeleton className="size-7" />
          <div className="flex gap-1.5">
            <Skeleton className="size-7" />
            <Skeleton className="size-7" />
          </div>
        </div>
      </aside>
      <div className="mx-auto flex w-full max-w-5xl flex-1 flex-col gap-6 px-6 py-7 md:px-8">
        <div className="flex flex-col gap-2">
          <Skeleton className="h-7 w-40" />
          <Skeleton className="h-4 w-72 max-w-full" />
        </div>
        <ListCardSkeleton rows={4} />
      </div>
    </div>
  );
}

function GuardError({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  return (
    <div role="alert" className="flex flex-col items-start gap-3 p-8">
      <p className="text-sm">{errorText(error)}</p>
      <Button variant="secondary" onClick={onRetry}>
        {t("common.retry")}
      </Button>
    </div>
  );
}
