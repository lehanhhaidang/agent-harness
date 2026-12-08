"use client";

import Link from "next/link";
import { useTranslation } from "react-i18next";

import { type DeploymentResponse, useApiErrorText } from "@/shared/api";
import {
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  PanelSkeleton,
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

/** Every channel of the app as a card (spec P2-08 example 5). */
export function DeploymentsPage({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const deployments = useDeployments(appId);

  if (deployments.isError) return <FormError>{errorText(deployments.error)}</FormError>;
  if (!deployments.data) return <PanelSkeleton lines={4} />;
  const hasConsole = deployments.data.some((deployment) => deployment.kind === "console");
  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
      {deployments.data.map((deployment) => (
        <DeploymentCard key={deployment.id} appId={appId} deployment={deployment} />
      ))}
      {hasConsole ? null : (
        <article className="flex flex-col gap-2 rounded-panel border border-dashed border-border p-4">
          <h3 className="font-semibold">{t("deployments.kinds.console")}</h3>
          <p className="text-sm text-muted">{t("deployments.kindHints.console")}</p>
          <Link
            href={`/apps/${appId}/deployments/console`}
            className="mt-auto text-sm font-medium text-primary hover:underline"
          >
            {t("deployments.setUp")}
          </Link>
        </article>
      )}
      <AddDeploymentCard appId={appId} />
    </div>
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

function DeploymentCard({ appId, deployment }: { appId: string; deployment: DeploymentResponse }) {
  const { t } = useTranslation();
  const update = useUpdateDeployment();
  const readiness = useAppReadiness(appId);
  const failing = readiness.data?.checks.filter(
    (check) => check.subject.id === deployment.id && check.status !== "done",
  );
  const href = deploymentHref(appId, deployment);
  return (
    <article className="flex flex-col gap-2 rounded-panel border border-border bg-surface p-4">
      <header className="flex items-start justify-between gap-2">
        <div className="flex min-w-0 flex-col">
          <span className="text-xs font-medium tracking-wide text-muted uppercase">
            {t(`deployments.kinds.${deployment.kind}`)}
          </span>
          <h3 className="truncate font-semibold">{deployment.name}</h3>
        </div>
        {deployment.kind === "console" ? null : (
          <Switch
            aria-label={t("deployments.enabled", { name: deployment.name })}
            checked={deployment.enabled}
            disabled={update.isPending}
            onCheckedChange={(checked) =>
              update.mutate({ path: { deployment_id: deployment.id }, body: { enabled: checked } })
            }
          />
        )}
      </header>
      <p className="text-sm text-muted">{summary(t as never, deployment)}</p>
      {failing && failing.length > 0 ? (
        <p className="text-xs text-danger">{t("readiness.toFix", { count: failing.length })}</p>
      ) : deployment.enabled ? (
        <p className="text-xs text-success">{t("readiness.ready")}</p>
      ) : null}
      <div className="mt-auto flex gap-3 pt-2 text-sm font-medium">
        <Link href={href} className="text-primary hover:underline">
          {t("deployments.manage")}
        </Link>
        {deployment.kind === "standalone" ? (
          <a
            href={`/s/${deployment.code}`}
            target="_blank"
            rel="noreferrer"
            className="text-primary hover:underline"
          >
            {t("deployments.open")}
          </a>
        ) : null}
      </div>
    </article>
  );
}

function AddDeploymentCard({ appId }: { appId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const create = useCreateDeployment();
  return (
    <article className="flex flex-col gap-2 rounded-panel border border-dashed border-border p-4">
      <h3 className="font-semibold">{t("deployments.add")}</h3>
      <ul className="flex flex-col gap-1 text-sm text-muted">
        {CREATABLE.map((kind) => (
          <li key={kind}>
            <span className="font-medium text-foreground">{t(`deployments.kinds.${kind}`)}</span>
            {" — "}
            {t(`deployments.kindHints.${kind}`)}
          </li>
        ))}
      </ul>
      <div className="mt-auto pt-2">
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
      </div>
    </article>
  );
}
