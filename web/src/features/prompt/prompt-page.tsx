"use client";

import { useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText } from "@/shared/api";
import { FormError, PageHeader, Skeleton } from "@/shared/ui";

import { PromptEditor } from "./prompt-editor";
import { PromptHistory } from "./prompt-history";
import { PromptPlayground } from "./prompt-playground";
import { usePrompt } from "./prompt-queries";

/** The agent's prompt: draft, publish, and history, with the playground beside it on wide screens. */
export function PromptPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const prompt = usePrompt(appId);
  // A rollback replaces the draft on the server; a new edition remounts the editor with it.
  const [edition, setEdition] = useState(0);

  if (prompt.isError) return <FormError>{errorText(prompt.error)}</FormError>;
  const state = prompt.data;
  if (!state) return <PromptSkeleton label={t("common.loading")} />;
  return (
    <>
      <PageHeader
        title={t("prompt.pageTitle")}
        description={
          state.published_version === null
            ? t("prompt.notPublished")
            : t("prompt.version", { version: state.published_version })
        }
      />
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex min-w-0 flex-col gap-6">
          <PromptEditor key={edition} state={state} />
          <PromptHistory state={state} onRestored={() => setEdition((current) => current + 1)} />
        </div>
        <div className="xl:sticky xl:top-16 xl:border-l xl:border-border xl:pl-6">
          <PromptPlayground appId={appId} />
        </div>
      </div>
    </>
  );
}

function PromptSkeleton({ label }: { label: string }) {
  return (
    <div role="status" aria-label={label} className="skeleton-reveal flex flex-col gap-6">
      <div className="flex flex-col gap-1.5">
        <Skeleton className="h-6 w-40" />
        <Skeleton className="h-4 w-80 max-w-full" />
      </div>
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_24rem]">
        <div className="flex flex-col gap-4 rounded-panel border border-border bg-surface p-5">
          <div className="flex items-center justify-between">
            <Skeleton className="h-5 w-32" />
            <Skeleton className="h-8 w-24" />
          </div>
          <Skeleton className="h-52 w-full" />
          <div className="flex justify-between">
            <Skeleton className="h-3.5 w-40" />
            <Skeleton className="h-3.5 w-20" />
          </div>
        </div>
        <div className="flex min-h-[22rem] flex-col justify-between gap-4 rounded-panel border border-border bg-surface p-5">
          <div className="flex flex-col gap-3">
            <Skeleton className="h-5 w-28" />
            <Skeleton className="ml-auto h-9 w-3/4 rounded-xl" />
            <Skeleton className="h-16 w-5/6 rounded-xl" />
          </div>
          <Skeleton className="h-10 w-full rounded-xl" />
        </div>
      </div>
    </div>
  );
}
