"use client";

import { type FormEvent, useState } from "react";
import { useTranslation } from "react-i18next";

import { checkResultText } from "@/features/providers";
import {
  apiErrorCode,
  type ManagedModelKind,
  type SystemCredentialResponse,
  useApiErrorText,
  type WorkspaceModelResponse,
  type WorkspaceModelsResponse,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { ROUTES } from "@/shared/routes";
import {
  Badge,
  Breadcrumbs,
  Button,
  ConfirmButton,
  Field,
  FieldControl,
  FormDialog,
  FormError,
  formText,
  ListCard,
  PageHeader,
  Panel,
  PanelSkeleton,
  SelectField,
  useToast,
} from "@/shared/ui";

import {
  useAddWorkspaceModel,
  useChangeWorkspaceModel,
  useCheckSystemCredential,
  useRemoveWorkspaceModel,
  useSetMonthlyTokens,
  useSystemCredentials,
  useWorkspaceModels,
} from "./system-queries";

const KINDS = ["chat", "embedding", "rerank"] as const satisfies readonly ManagedModelKind[];

/** The models lent to one workspace, and how many tokens it may use in a month. */
export function WorkspaceModelsPage({ workspaceId }: { workspaceId: string }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const view = useWorkspaceModels(workspaceId);
  const credentials = useSystemCredentials();
  const error = view.error ?? credentials.error;
  const loaded = view.data && credentials.data;

  return (
    <>
      <Breadcrumbs
        ariaLabel={t("nav.breadcrumb")}
        items={[
          { label: t("system.workspaces.title"), href: ROUTES.systemWorkspaces },
          { label: view.data?.workspace_name ?? "…" },
        ]}
      />
      <PageHeader
        title={t("system.models.title", { workspace: view.data?.workspace_name ?? "…" })}
        description={t("system.models.description")}
        actions={
          credentials.data?.length ? (
            <AddModelDialog workspaceId={workspaceId} credentials={credentials.data} />
          ) : null
        }
      />
      <FormError>{error ? errorText(error) : null}</FormError>
      {!loaded && !error ? <PanelSkeleton label={t("common.loading")} /> : null}
      {loaded ? (
        <>
          <ModelList
            workspaceId={workspaceId}
            models={view.data.models}
            credentials={credentials.data}
          />
          <TokensPanel workspaceId={workspaceId} view={view.data} />
        </>
      ) : null}
    </>
  );
}

function ModelList({
  workspaceId,
  models,
  credentials,
}: {
  workspaceId: string;
  models: WorkspaceModelResponse[];
  credentials: SystemCredentialResponse[];
}) {
  const { t } = useTranslation();
  if (models.length === 0) {
    return (
      <p className="text-sm text-muted">
        {t(credentials.length ? "system.models.none" : "system.models.needKey")}
      </p>
    );
  }
  return (
    <ListCard>
      <ul aria-label={t("system.models.list")} className="divide-y divide-border">
        {models.map((model) => (
          <ModelRow
            key={model.id}
            workspaceId={workspaceId}
            model={model}
            credentials={credentials}
          />
        ))}
      </ul>
    </ListCard>
  );
}

function ModelRow({
  workspaceId,
  model,
  credentials,
}: {
  workspaceId: string;
  model: WorkspaceModelResponse;
  credentials: SystemCredentialResponse[];
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const change = useChangeWorkspaceModel(workspaceId);
  const remove = useRemoveWorkspaceModel(workspaceId);
  const path = { workspace_id: workspaceId, model_id: model.id };
  const inUse = remove.isError && apiErrorCode(remove.error) === "managed_model_in_use";

  return (
    <li className="flex flex-wrap items-center justify-between gap-3 px-4 py-3 text-sm">
      <div className="flex min-w-0 flex-1 basis-56 flex-col gap-0.5">
        <div className="flex flex-wrap items-center gap-2">
          <span className="truncate font-medium">{model.alias}</span>
          <Badge>{t(`system.models.kinds.${model.kind}`)}</Badge>
        </div>
        <span className="truncate text-xs text-muted">
          {model.credential_label} · {model.upstream_model}
        </span>
      </div>
      <div className="flex flex-wrap items-center gap-2">
        <FormDialog
          label={t("system.models.edit")}
          submitLabel={t("common.save")}
          variant="secondary"
          title={t("system.models.editTitle", { name: model.alias })}
          description={t("system.models.editDescription", { name: model.alias })}
          cancelLabel={t("common.cancel")}
          error={change.isError ? errorText(change.error) : null}
          pending={change.isPending}
          onOpen={change.reset}
          onSubmit={(form, close) =>
            change.mutate(
              {
                path,
                body: {
                  credential_id: formText(form, "credential_id"),
                  upstream_model: formText(form, "upstream_model"),
                },
              },
              { onSuccess: close },
            )
          }
        >
          <UpstreamFields kind={model.kind} credentials={credentials} model={model} />
        </FormDialog>
        <ConfirmButton
          title={t("system.models.removeTitle", { name: model.alias })}
          description={t("system.models.removeDescription")}
          confirmLabel={t("system.models.remove")}
          cancelLabel={t("common.cancel")}
          disabled={remove.isPending}
          onConfirm={() => remove.mutate({ path })}
        >
          {t("system.models.remove")}
        </ConfirmButton>
      </div>
      {inUse ? (
        <div role="alert" className="flex w-full flex-wrap items-center gap-3 text-warning">
          <span className="min-w-0 flex-1 basis-64">
            {t("system.models.inUse", { name: model.alias, uses: usedBy(remove.error) })}
          </span>
          <Button
            variant="danger"
            disabled={remove.isPending}
            onClick={() => remove.mutate({ path, query: { force: true } })}
          >
            {t("system.models.removeAnyway")}
          </Button>
        </div>
      ) : (
        <FormError>{remove.isError ? errorText(remove.error) : null}</FormError>
      )}
    </li>
  );
}

/** The names in a `managed_model_in_use` error; its extra fields are not in the API schema. */
function usedBy(error: unknown): string {
  const uses = (error as { used_by?: { name: string }[] } | null)?.used_by ?? [];
  return uses.map((use) => use.name).join(", ");
}

function AddModelDialog({
  workspaceId,
  credentials,
}: {
  workspaceId: string;
  credentials: SystemCredentialResponse[];
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const add = useAddWorkspaceModel(workspaceId);
  const [kind, setKind] = useState<ManagedModelKind>("chat");

  return (
    <FormDialog
      label={t("system.models.add")}
      title={t("system.models.addTitle")}
      cancelLabel={t("common.cancel")}
      error={add.isError ? errorText(add.error) : null}
      pending={add.isPending}
      onOpen={add.reset}
      onSubmit={(form, close) =>
        add.mutate(
          {
            path: { workspace_id: workspaceId },
            body: {
              alias: formText(form, "alias"),
              kind,
              credential_id: formText(form, "credential_id"),
              upstream_model: formText(form, "upstream_model"),
            },
          },
          { onSuccess: close },
        )
      }
    >
      <Field label={t("system.models.alias")} description={t("system.models.aliasHint")}>
        <FieldControl name="alias" required maxLength={200} />
      </Field>
      <SelectField
        name="kind"
        label={t("system.models.kind")}
        value={kind}
        onValueChange={(next) => setKind(KINDS.find((item) => item === next) ?? "chat")}
        options={KINDS.map((item) => ({ value: item, label: t(`system.models.kinds.${item}`) }))}
      />
      <UpstreamFields kind={kind} credentials={credentials} />
    </FormDialog>
  );
}

/** The key and the real model, with a test that makes one small call. */
function UpstreamFields({
  kind,
  credentials,
  model,
}: {
  kind: ManagedModelKind;
  credentials: SystemCredentialResponse[];
  model?: WorkspaceModelResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const check = useCheckSystemCredential();
  const [credential, setCredential] = useState(model?.credential_id ?? credentials[0]?.id ?? "");
  const [upstream, setUpstream] = useState(model?.upstream_model ?? "");

  return (
    <>
      <SelectField
        name="credential_id"
        label={t("system.models.credential")}
        value={credential}
        onValueChange={setCredential}
        options={credentials.map((item) => ({ value: item.id, label: item.label }))}
      />
      <Field label={t("system.models.upstream")}>
        <FieldControl
          name="upstream_model"
          required
          maxLength={200}
          value={upstream}
          onChange={(event) => setUpstream(event.target.value)}
        />
      </Field>
      <div className="flex flex-wrap items-center gap-3">
        <Button
          variant="secondary"
          disabled={check.isPending || !upstream.trim() || !credential}
          onClick={() =>
            check.mutate({
              path: { credential_id: credential },
              body: { kind, model: upstream.trim() },
            })
          }
        >
          {t("system.models.test")}
        </Button>
        {check.data ? (
          <p
            role="status"
            className={check.data.ok ? "text-sm text-success" : "text-sm text-danger"}
          >
            {t(checkResultText(check.data))}
          </p>
        ) : null}
        <FormError>{check.isError ? errorText(check.error) : null}</FormError>
      </div>
    </>
  );
}

function TokensPanel({
  workspaceId,
  view,
}: {
  workspaceId: string;
  view: WorkspaceModelsResponse;
}) {
  const { t } = useTranslation();
  const format = useFormat();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSetMonthlyTokens(workspaceId);
  const used = format.number(view.used_tokens);

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const raw = formText(new FormData(event.currentTarget), "monthly_tokens").trim();
    save.mutate(
      {
        path: { workspace_id: workspaceId },
        body: { monthly_tokens: raw === "" ? null : Number(raw) },
      },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <Panel title={t("system.models.tokens")} description={t("system.models.tokensHint")}>
      <p className="text-sm font-medium">
        {view.monthly_tokens === null
          ? t("system.models.used", { used })
          : t("system.models.usedOf", { used, limit: format.number(view.monthly_tokens) })}
      </p>
      {view.usage.length > 0 ? (
        <ul className="flex flex-col gap-1 text-xs text-muted">
          {view.usage.map((row) => (
            <li key={`${row.alias}:${row.provider}:${row.upstream_model}`}>
              {t("system.models.row", {
                alias: row.alias,
                model: row.upstream_model,
                input: format.number(row.input_tokens),
                output: format.number(row.output_tokens),
              })}
            </li>
          ))}
        </ul>
      ) : null}
      <form onSubmit={submit} className="flex flex-col gap-4">
        <Field label={t("system.models.limit")} description={t("system.models.limitHint")}>
          <FieldControl
            name="monthly_tokens"
            type="number"
            min={0}
            defaultValue={view.monthly_tokens ?? ""}
          />
        </Field>
        <FormError>{save.isError ? errorText(save.error) : null}</FormError>
        <div className="flex justify-end">
          <Button type="submit" disabled={save.isPending}>
            {t("common.save")}
          </Button>
        </div>
      </form>
    </Panel>
  );
}
