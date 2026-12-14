"use client";

import { ArrowRight, ExternalLink } from "lucide-react";
import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import {
  cx,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  ListCard,
  ListCardSkeleton,
  PageHeader,
  SelectField,
  Switch,
} from "@/shared/ui";

import { useAppReadiness } from "../apps/app-readiness";
import { useCreateDeployment, useDeployments, useUpdateDeployment } from "./deployment-queries";

const CREATABLE = ["widget", "standalone", "api"] as const;
type Creatable = (typeof CREATABLE)[number];

export function deploymentHref(appId: string, deployment: DeploymentResponse): string {
  return `/apps/${appId}/deployments/${deployment.id}`;
}

/** Every channel of the app as a divided list, with a dialog to add another channel. */
export function DeploymentsPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useDeployments(appId);

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) {
    return (
      <>
        <PageHeader title={t("appNav.deployments")} />
        <ListCardSkeleton rows={3} label={t("common.loading")} />
      </>
    );
  }
  const hasConsole = deployments.data.some((deployment) => deployment.kind === "console");

  return (
    <>
      <PageHeader title={t("appNav.deployments")} actions={<AddDeploymentDialog appId={appId} />} />
      <ListCard>
        {deployments.data.map((deployment) => (
          <DeploymentRow key={deployment.id} appId={appId} deployment={deployment} />
        ))}
        {hasConsole ? null : (
          <Link
            href={`/apps/${appId}/deployments/console`}
            className="group flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/4"
          >
            <div className="flex min-w-0 flex-col gap-0.5">
              <div className="flex items-center gap-2">
                <span aria-hidden="true" className="size-2 shrink-0 rounded-full bg-muted/35" />
                <span className="text-sm font-medium">{t("deployments.kinds.console")}</span>
              </div>
              <p className="pl-4 text-xs text-muted">{t("deployments.kindHints.console")}</p>
            </div>
            <span className="inline-flex items-center gap-1 text-xs font-medium text-muted transition-colors group-hover:text-foreground">
              {t("deployments.setUp")}
              <ArrowRight
                size={13}
                aria-hidden="true"
                className="transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
              />
            </span>
          </Link>
        )}
      </ListCard>
    </>
  );
}

function summary(
  t: (key: string, options?: Record<string, unknown>) => string,
  deployment: DeploymentResponse,
): string {
  switch (deployment.kind) {
    case "widget":
      return t("deployments.summary.widget", {
        count: deployment.allowed_origins.length,
        mode: deployment.anonymous_enabled ? t("deployments.anonymous") : t("deployments.signedIn"),
      });
    case "standalone":
      return `/s/${deployment.code} · ${deployment.anonymous_enabled ? t("deployments.public") : t("deployments.private")}`;
    case "api":
      return t("deployments.summary.api");
    default:
      return deployment.enabled
        ? t("deployments.summary.consoleOn")
        : t("deployments.summary.consoleOff");
  }
}

function DeploymentRow({ appId, deployment }: { appId: string; deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const update = useUpdateDeployment();
  const readiness = useAppReadiness(appId);
  const failing = readiness.data?.checks.filter(
    (check) => check.subject.id === deployment.id && check.status !== "done",
  );
  const href = deploymentHref(appId, deployment);
  const hasIssue = Boolean(failing && failing.length > 0);

  return (
    <div className="group flex flex-wrap items-center justify-between gap-4 px-4 py-3.5 transition-colors hover:bg-foreground/4">
      <Link href={href} className="flex min-w-0 flex-1 flex-col gap-1">
        <div className="flex flex-wrap items-center gap-2.5">
          <span
            aria-hidden="true"
            className={cx(
              "size-2 shrink-0 rounded-full",
              hasIssue ? "bg-danger" : deployment.enabled ? "bg-success" : "bg-muted/35",
            )}
          />
          <span className="truncate text-sm font-medium text-foreground">{deployment.name}</span>
          <span className="rounded bg-foreground/6 px-1.5 py-0.5 text-[11px] text-muted">
            {t(`deployments.kinds.${deployment.kind}`)}
          </span>
          {hasIssue && failing ? (
            <span className="text-xs font-medium text-danger">
              {t("readiness.toFix", { count: failing.length })}
            </span>
          ) : null}
        </div>
        <p className="pl-4.5 text-xs text-muted">{summary(t as never, deployment)}</p>
      </Link>

      <div className="flex items-center gap-2.5">
        {deployment.kind === "standalone" ? (
          <a
            href={`/s/${deployment.code}`}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center gap-1 rounded-control px-2.5 text-xs font-medium text-muted transition-colors hover:bg-foreground/5 hover:text-foreground"
          >
            {t("deployments.open")}
            <ExternalLink size={12} aria-hidden="true" />
          </a>
        ) : null}
        {deployment.kind === "console" ? null : (
          <Switch
            aria-label={t("deployments.enabled", { name: deployment.name })}
            checked={
              update.isPending
                ? (update.variables?.body.enabled ?? deployment.enabled)
                : deployment.enabled
            }
            onCheckedChange={(checked) => {
              if (!update.isPending) {
                update.mutate({
                  path: { deployment_id: deployment.id },
                  body: { enabled: checked },
                });
              }
            }}
          />
        )}
        <Link
          href={href}
          className="inline-flex h-8 items-center gap-1 rounded-control px-2.5 text-xs font-medium text-muted transition-colors hover:bg-foreground/5 hover:text-foreground"
        >
          {t("deployments.manage")}
          <ArrowRight
            size={13}
            aria-hidden="true"
            className="transition-transform duration-150 group-hover:translate-x-0.5 motion-reduce:transition-none"
          />
        </Link>
      </div>
    </div>
  );
}

function AddDeploymentDialog({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateDeployment();
  return (
    <FormDialog
      label={t("deployments.add")}
      title={t("deployments.addTitle")}
      cancelLabel={t("common.cancel")}
      error={create.isError ? errorText(create.error) : null}
      pending={create.isPending}
      onOpen={create.reset}
      onSubmit={(form, close) =>
        create.mutate(
          {
            path: { app_id: appId },
            body: {
              kind: formText(form, "kind") as Creatable,
              name: formText(form, "name").trim(),
            },
          },
          { onSuccess: close },
        )
      }
    >
      <SelectField
        name="kind"
        label={t("deployments.kind")}
        defaultValue="widget"
        required
        options={CREATABLE.map((kind) => ({
          value: kind,
          label: t(`deployments.kinds.${kind}`),
        }))}
      />
      <Field label={t("fields.name")}>
        <FieldControl name="name" required maxLength={128} />
      </Field>
    </FormDialog>
  );
}
