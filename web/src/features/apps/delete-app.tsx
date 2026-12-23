"use client";

import { useQueryClient } from "@tanstack/react-query";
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

type Checked = { preview?: AppDeletionResponse; error?: unknown };

/** Deletes the agent for good, once nothing else uses it. */
export function DeleteAppPanel({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const queryClient = useQueryClient();
  const [open, setOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [checked, setChecked] = useState<Checked>({});

  /** Asks the server every time, since what uses the agent changes on other pages. The dialog opens with the
   * answer, so it never grows in front of the user. */
  async function check() {
    setChecking(true);
    const query = previewAppDeletionOptions({ path: { app_id: app.id } });
    try {
      setChecked({ preview: await queryClient.fetchQuery({ ...query, staleTime: 0 }) });
    } catch (error) {
      setChecked({ error });
    }
    setChecking(false);
    setOpen(true);
  }

  const { preview } = checked;
  return (
    <Panel title={t("apps.deleteTitle")} description={t("apps.deleteHint")}>
      <div>
        <Button variant="danger" disabled={checking} onClick={() => void check()}>
          {t("common.delete")}
        </Button>
      </div>
      {preview && preview.used_by.length === 0 ? (
        <ConfirmDelete
          app={app}
          preview={preview}
          open={open}
          onOpenChange={setOpen}
          onInUse={() => void check()}
        />
      ) : (
        <CannotDelete app={app} checked={checked} open={open} onOpenChange={setOpen} />
      )}
    </Panel>
  );
}

type DialogProps = { app: AppResponse; open: boolean; onOpenChange: (open: boolean) => void };

function CannotDelete({ app, checked, open, onOpenChange }: DialogProps & { checked: Checked }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const usedBy = checked.preview?.used_by ?? [];
  const title = usedBy.length ? "apps.deleteBlockedTitle" : "apps.deleteConfirm";
  return (
    <DialogRoot open={open} onOpenChange={onOpenChange}>
      <DialogContent
        title={t(title, { name: app.name })}
        description={usedBy.length ? t("apps.deleteBlockedHint") : undefined}
      >
        <div className="flex flex-col gap-4">
          <FormError>{checked.error ? errorText(checked.error) : null}</FormError>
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
  onInUse,
}: DialogProps & { preview: AppDeletionResponse; onInUse: () => void }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const router = useRouter();
  const toast = useToast();
  const remove = useDeleteApp();

  function confirm() {
    remove.mutate(
      { path: { app_id: app.id } },
      {
        onSuccess: () => {
          toast.add({ title: t("apps.deleted", { name: app.name }) });
          router.replace(ROUTES.agents);
        },
        onError: (error) => {
          // Something started using the agent meanwhile: ask again, which shows where.
          if (apiErrorCode(error) === ERROR_CODES.appInUse) onInUse();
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
