"use client";

import Link from "next/link";
import { useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";

import {
  type AppResponse,
  type AppToolsResponse,
  type AttachedToolResponse,
  type PolicyLimitsResponse,
  useApiErrorText,
} from "@/shared/api";
import {
  Badge,
  Button,
  ConfirmButton,
  Field,
  FieldControl,
  FormError,
  formText,
  ListCardSkeleton,
  PageHeader,
  Panel,
  Switch,
  useToast,
} from "@/shared/ui";

import { AddToolDialog } from "./add-tool-dialog";
import {
  useAdmitsVisitors,
  useAttachedTools,
  useDetachTool,
  useEditAttachedTool,
  useSetToolLimits,
} from "./app-tool-queries";
import { PolicyForm } from "./policy-form";

/** The tools an app's answers may use (spec P3-09, items 4-6). */
export function AppToolsSection({ app }: { app: AppResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const tools = useAttachedTools(app.id);
  if (tools.isError) return <FormError>{errorText(tools.error)}</FormError>;
  if (!tools.data) {
    return (
      <>
        <PageHeader title={t("appNav.tools")} description={t("appTools.description")} />
        <ListCardSkeleton rows={3} dot={false} label={t("common.loading")} />
      </>
    );
  }
  const { limits } = tools.data;
  return (
    <>
      <PageHeader
        title={t("appNav.tools")}
        description={t("appTools.description")}
        actions={<AddToolDialog app={app} limits={limits} />}
      />
      <Panel>
        {tools.data.tools.length === 0 ? (
          <p className="text-sm text-muted">{t("appTools.empty")}</p>
        ) : null}
        <ul className="flex flex-col">
          {tools.data.tools.map((tool) => (
            <AttachedToolRow key={tool.tool} app={app} tool={tool} limits={limits} />
          ))}
        </ul>
      </Panel>
      <CallLimitPanel app={app} tools={tools.data} />
    </>
  );
}

function AttachedToolRow({
  app,
  tool,
  limits,
}: {
  app: AppResponse;
  tool: AttachedToolResponse;
  limits: PolicyLimitsResponse;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const edit = useEditAttachedTool();
  const detach = useDetachTool();
  const visitors = useAdmitsVisitors(app.id);
  const [editing, setEditing] = useState(false);
  const path = { app_id: app.id, tool: tool.tool };
  const name = tool.display_label ?? tool.tool;
  const mode = tool.policy.condition ? "conditional" : tool.policy.mode;
  const asks = tool.policy.mode === "approval";

  return (
    // The readiness list links here by the tool's name.
    <li
      id={tool.tool}
      className="flex scroll-mt-6 flex-col gap-3 border-t border-border py-4 first:border-t-0 first:pt-0"
    >
      <div className="flex flex-wrap items-center gap-2">
        <Switch
          aria-label={t("appTools.enabled", { name })}
          checked={edit.isPending ? (edit.variables?.body.enabled ?? tool.enabled) : tool.enabled}
          onCheckedChange={(enabled) => {
            if (!edit.isPending) edit.mutate({ path, body: { enabled } });
          }}
        />
        <span className="font-medium">{name}</span>
        {tool.display_label ? <code className="text-xs text-muted">{tool.tool}</code> : null}
        <Badge>{t(`tools.sources.${tool.source}`)}</Badge>
        {tool.unavailable ? (
          <Link href="/tools">
            <Badge tone="danger">{t(`appTools.unavailable.${tool.unavailable}`)}</Badge>
          </Link>
        ) : null}
        {tool.changed ? <Badge tone="warning">{t("appTools.changed")}</Badge> : null}
        <span className="ml-auto flex gap-2">
          <Button variant="secondary" disabled={editing} onClick={() => setEditing(true)}>
            {t("common.edit")}
          </Button>
          <ConfirmButton
            title={t("appTools.detachTitle", { name })}
            description={t("appTools.detachDescription")}
            confirmLabel={t("common.remove")}
            cancelLabel={t("common.cancel")}
            disabled={detach.isPending}
            onConfirm={() => detach.mutate({ path })}
          >
            {t("common.remove")}
          </ConfirmButton>
        </span>
      </div>
      <p className="text-sm text-muted">
        {t(`appTools.modes.${mode}`)}
        {asks ? ` · ${t(`appTools.approvedBy.${tool.approver}`)}` : ""}
      </p>
      {tool.warnings.length ? (
        <p className="text-sm text-warning">{t("appTools.nestedApproval")}</p>
      ) : null}
      <FormError>{edit.isError && !editing ? errorText(edit.error) : null}</FormError>
      <FormError>{detach.isError ? errorText(detach.error) : null}</FormError>
      {editing ? (
        <div className="rounded-control border border-border p-4">
          <PolicyForm
            tool={tool}
            visitors={visitors}
            limits={limits}
            submitLabel={t("common.save")}
            pending={edit.isPending}
            error={edit.isError ? errorText(edit.error) : null}
            onCancel={() => setEditing(false)}
            onSubmit={(body) =>
              edit.mutate(
                { path, body },
                {
                  onSuccess: () => {
                    toast.add({ title: t("common.saved") });
                    setEditing(false);
                  },
                },
              )
            }
          />
        </div>
      ) : null}
    </li>
  );
}

/** How many tool calls one answer may make. */
function CallLimitPanel({ app, tools }: { app: AppResponse; tools: AppToolsResponse }) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const toast = useToast();
  const save = useSetToolLimits();

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const text = formText(new FormData(event.currentTarget), "max_tool_calls").trim();
    save.mutate(
      { path: { app_id: app.id }, body: { max_tool_calls: text ? Number(text) : null } },
      { onSuccess: () => toast.add({ title: t("common.saved") }) },
    );
  }

  return (
    <Panel title={t("appTools.limits")}>
      <form onSubmit={submit} className="flex flex-wrap items-end gap-3">
        <Field
          label={t("appTools.maxToolCalls")}
          description={t("tools.upTo", { value: tools.limits.max_tool_calls })}
          className="w-64"
        >
          <FieldControl
            key={tools.max_tool_calls}
            name="max_tool_calls"
            type="number"
            min={0}
            max={tools.limits.max_tool_calls}
            defaultValue={tools.max_tool_calls}
          />
        </Field>
        <Button type="submit" variant="secondary" disabled={save.isPending}>
          {t("common.save")}
        </Button>
      </form>
      <FormError>{save.isError ? errorText(save.error) : null}</FormError>
    </Panel>
  );
}
