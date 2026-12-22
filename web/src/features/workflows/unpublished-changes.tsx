"use client";

import { type ReactNode, useMemo, useState } from "react";
import { useTranslation } from "react-i18next";

import { useApiErrorText, type WorkflowResponse } from "@/shared/api";
import {
  Button,
  ConfirmButton,
  DialogClose,
  DialogContent,
  DialogRoot,
  FormError,
} from "@/shared/ui";

import { type DraftChanges, draftChanges, type ValueChange } from "./draft-changes";
import type { Graph } from "./graph";
import { useRestoreWorkflowVersion, useWorkflowVersion } from "./workflow-queries";

/** Shows beside Publish while the draft differs from the published version, and opens what differs. */
export function UnpublishedChanges({
  workflow,
  graph,
  saving,
  onRestored,
}: {
  workflow: WorkflowResponse;
  graph: Graph;
  /** The draft is still being saved, so it cannot be replaced yet. */
  saving: boolean;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  const [open, setOpen] = useState(false);
  const published = useWorkflowVersion(workflow.id, workflow.published_version);
  const before = published.data?.graph as Graph | undefined;
  const changes = useMemo(() => (before ? draftChanges(before, graph) : null), [before, graph]);
  if (!before || !changes || (!changes.count && !open)) return null;
  return (
    <>
      <Button
        variant="ghost"
        className="px-2"
        aria-label={t("workflows.canvas.changes.count", { count: changes.count })}
        onClick={() => setOpen(true)}
      >
        <span aria-hidden="true" className="size-2 rounded-full bg-warning" />
        <span className="max-xl:hidden">
          {t("workflows.canvas.changes.count", { count: changes.count })}
        </span>
        <span className="xl:hidden">{changes.count}</span>
      </Button>
      <DialogRoot open={open} onOpenChange={setOpen}>
        <DialogContent
          size="xl"
          title={t("workflows.canvas.changes.title", { version: workflow.published_version })}
          description={t("workflows.canvas.changes.hint")}
        >
          <ChangeList changes={changes} before={before} after={graph} />
          <Footer
            workflow={workflow}
            disabled={saving || !changes.count}
            onRestored={() => {
              setOpen(false);
              onRestored();
            }}
          />
        </DialogContent>
      </DialogRoot>
    </>
  );
}

function Footer({
  workflow,
  disabled,
  onRestored,
}: {
  workflow: WorkflowResponse;
  disabled: boolean;
  onRestored: () => void;
}) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const restore = useRestoreWorkflowVersion();
  const version = workflow.published_version;
  return (
    <>
      <FormError>{restore.isError ? errorText(restore.error) : null}</FormError>
      <div className="mt-4 flex justify-end gap-2">
        <DialogClose render={<Button variant="secondary" />}>{t("workflows.close")}</DialogClose>
        <ConfirmButton
          disabled={disabled || restore.isPending || version === null}
          title={t("workflows.canvas.changes.discardTitle")}
          description={t("workflows.canvas.changes.discardHint", { version })}
          confirmLabel={t("workflows.canvas.changes.discard")}
          cancelLabel={t("common.cancel")}
          onConfirm={() => {
            if (version === null) return;
            restore.mutate(
              { path: { workflow_id: workflow.id, version } },
              { onSuccess: onRestored },
            );
          }}
        >
          {t("workflows.canvas.changes.discard")}
        </ConfirmButton>
      </div>
    </>
  );
}

function ChangeList({
  changes,
  before,
  after,
}: {
  changes: DraftChanges;
  before: Graph;
  after: Graph;
}) {
  const { t } = useTranslation();
  const nameIn = (graph: Graph, key: string) => {
    const node = graph.nodes.find((item) => item.key === key);
    return node ? node.title || t(`workflows.nodes.${node.type}`) : key;
  };
  const connection = (graph: Graph, edge: Graph["edges"][number]) =>
    `${nameIn(graph, edge.source)} → ${nameIn(graph, edge.target)}`;
  if (!changes.count)
    return <p className="text-sm text-muted">{t("workflows.canvas.changes.none")}</p>;
  return (
    <ul className="flex max-h-[55vh] flex-col divide-y divide-border overflow-y-auto text-sm">
      {changes.changed.map(({ node, values }) => (
        <Item key={node.key} kind="changed" name={nameIn(after, node.key)}>
          <dl className="mt-2 flex flex-col gap-2">
            {values.map((change) => (
              <Value key={change.path.join(".")} change={change} />
            ))}
          </dl>
        </Item>
      ))}
      {changes.added.map((node) => (
        <Item key={node.key} kind="added" name={nameIn(after, node.key)} />
      ))}
      {changes.removed.map((node) => (
        <Item key={node.key} kind="removed" name={nameIn(before, node.key)} />
      ))}
      {changes.connected.map((edge) => (
        <Item key={JSON.stringify(edge)} kind="connected" name={connection(after, edge)} />
      ))}
      {changes.disconnected.map((edge) => (
        <Item key={JSON.stringify(edge)} kind="disconnected" name={connection(before, edge)} />
      ))}
    </ul>
  );
}

const TONES = {
  changed: "text-warning",
  added: "text-success",
  removed: "text-danger",
  connected: "text-success",
  disconnected: "text-danger",
} as const;

function Item({
  kind,
  name,
  children,
}: {
  kind: keyof typeof TONES;
  name: string;
  children?: ReactNode;
}) {
  const { t } = useTranslation();
  return (
    <li className="py-3">
      <div className="flex items-baseline justify-between gap-3">
        <span className="min-w-0 font-medium break-words">{name}</span>
        <span className={`shrink-0 text-xs ${TONES[kind]}`}>
          {t(`workflows.canvas.changes.${kind}`)}
        </span>
      </div>
      {children}
    </li>
  );
}

function Value({ change: { path, before, after } }: { change: ValueChange }) {
  const { t } = useTranslation();
  const [first = "", ...rest] = path;
  const name = t([`workflows.canvas.changes.fields.${first}`, `workflows.settingNames.${first}`], {
    defaultValue: first,
  });
  return (
    <div>
      <dt className="text-xs text-muted">{[name, ...rest].join(" · ")}</dt>
      <dd className="mt-0.5 grid gap-1 font-mono text-xs sm:grid-cols-2">
        <Side label={t("workflows.canvas.changes.before")} value={before} />
        <Side label={t("workflows.canvas.changes.after")} value={after} />
      </dd>
    </div>
  );
}

function Side({ label, value }: { label: string; value: unknown }) {
  const { t } = useTranslation();
  const empty = value === undefined || value === null || value === "";
  return (
    <div className="max-h-32 overflow-y-auto rounded-control bg-foreground/5 p-2 break-words whitespace-pre-wrap">
      <span className="block font-sans text-muted">{label}: </span>
      {empty ? (
        <span className="text-muted">{t("workflows.canvas.changes.empty")}</span>
      ) : typeof value === "string" ? (
        value
      ) : (
        JSON.stringify(value, null, 2)
      )}
    </div>
  );
}
