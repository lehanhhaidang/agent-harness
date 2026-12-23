"use client";

import { useQuery, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { useTranslation } from "react-i18next";

import {
  apiErrorCode,
  type AppDeletionResponse,
  type AppResponse,
  type AppUseResponse,
  ERROR_CODES,
  previewAppDeletionOptions,
  previewAppDeletionQueryKey,
  useApiErrorText,
} from "@/shared/api";
import { ROUTES } from "@/shared/routes";
import {
  Button,
  DialogContent,
  DialogRoot,
  FormError,
  Panel,
  TypeToConfirmDialog,
  useToast,
} from "@/shared/ui";

import { useDeleteApp } from "./app-queries";

const USE_HREF: Record<AppUseResponse["kind"], (id: string) => string> = {
  workflow: ROUTES.workflow,
  agent: ROUTES.agentTools,
  evaluation: ROUTES.evaluation,
};
const LIST_CLASS =
  "flex max-h-48 flex-col gap-1 overflow-y-auto rounded-control border border-border bg-background px-3 py-2 text-sm";

/** Deletes the agent for good, once nothing else uses it. */
export function DeleteAppPanel({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  return (
    <Panel title={t("apps.deleteTitle")} description={t("apps.deleteHint")}>
      <div>
        <Button variant="danger" onClick={() => setOpen(true)}>
          {t("common.delete")}
        </Button>
      </div>
      <DeleteAppDialog app={app} open={open} onOpenChange={setOpen} />
    </Panel>
  );
}

type DialogProps = { app: AppResponse; open: boolean; onOpenChange: (open: boolean) => void };

/** Asks the server on every opening: what uses the agent changes on other pages. */
function DeleteAppDialog({ app, open, onOpenChange }: DialogProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const path = { app_id: app.id };
  const preview = useQuery({ ...previewAppDeletionOptions({ path }), enabled: open, gcTime: 0 });

  if (preview.data && !preview.isFetching && preview.data.used_by.length === 0) {
    return (
      <ConfirmDelete app={app} preview={preview.data} open={open} onOpenChange={onOpenChange} />
    );
  }
  const usedBy = preview.isFetching ? [] : (preview.data?.used_by ?? []);
  const title = usedBy.length ? "apps.deleteBlockedTitle" : "apps.deleteConfirm";
  return (
    <DialogRoot open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title={t(title, { name: app.name })}
        description={usedBy.length ? t("apps.deleteBlockedHint") : undefined}
      >
        <div className="flex flex-col gap-4">
          {preview.isFetching ? (
            <p role="status" className="text-sm text-muted">
              {t("apps.deleteChecking")}
            </p>
          ) : null}
          <FormError>
            {preview.isError && !preview.isFetching ? errorText(preview.error) : null}
          </FormError>
          {usedBy.length ? <Uses usedBy={usedBy} /> : null}
          <div className="flex justify-end">
            <Button variant="secondary" onClick={() => onOpenChange(false)}>
              {t("common.close")}
            </Button>
          </div>
        </div>
      </DialogContent>
    </DialogRoot>
  );
}

function Uses({ usedBy }: { usedBy: AppUseResponse[] }) {
  const { t } = useTranslation();
  return (
    <ul className={LIST_CLASS}>
      {usedBy.map((use) => (
        <li key={`${use.kind}-${use.id}`} className="flex flex-wrap items-baseline gap-x-2">
          <Link href={USE_HREF[use.kind](use.id)} className="font-medium underline">
            {use.name}
          </Link>
          <span className="text-xs text-muted">{t(`apps.deleteUses.${use.kind}`)}</span>
        </li>
      ))}
    </ul>
  );
}

function ConfirmDelete({
  app,
  preview,
  open,
  onOpenChange,
}: DialogProps & { preview: AppDeletionResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const queryClient = useQueryClient();
  const router = useRouter();
  const toast = useToast();
  const remove = useDeleteApp();
  const path = { app_id: app.id };

  function confirm() {
    remove.mutate(
      { path },
      {
        onSuccess: () => {
          toast.add({ title: t("apps.deleted", { name: app.name }) });
          router.replace(ROUTES.agents);
        },
        onError: (error) => {
          // Something started using the agent meanwhile: ask again, which shows where.
          if (apiErrorCode(error) === ERROR_CODES.appInUse)
            void queryClient.invalidateQueries({ queryKey: previewAppDeletionQueryKey({ path }) });
        },
      },
    );
  }

  return (
    <TypeToConfirmDialog
      open={open}
      onOpenChange={onOpenChange}
      title={t("apps.deleteConfirm", { name: app.name })}
      description={t("apps.deleteHint")}
      expectedText={app.name}
      promptLabel={t("common.confirmType", { name: app.name })}
      confirmLabel={t("common.delete")}
      cancelLabel={t("common.cancel")}
      pending={remove.isPending || remove.isSuccess}
      error={remove.isError ? errorText(remove.error) : null}
      onConfirm={confirm}
    >
      <Losses preview={preview} />
    </TypeToConfirmDialog>
  );
}

function Losses({ preview }: { preview: AppDeletionResponse }) {
  const { t } = useTranslation();
  return (
    <>
      {preview.channels.length ? (
        <div className="flex flex-col gap-1.5">
          <p className="text-sm">{t("apps.deleteChannels")}</p>
          <ul className={LIST_CLASS}>
            {preview.channels.map((channel) => (
              <li key={channel.id}>
                {channel.name}{" "}
                <span className="text-xs text-muted">{t(`deployments.kinds.${channel.kind}`)}</span>
              </li>
            ))}
          </ul>
        </div>
      ) : null}
      {preview.conversation_count ? (
        <p className="text-sm">
          {t("apps.deleteConversations", { count: preview.conversation_count })}
        </p>
      ) : null}
    </>
  );
}
