"use client";

import { useMutation, useQuery } from "@tanstack/react-query";
import { TriangleAlert } from "lucide-react";
import { type ReactNode, useState } from "react";
import { useTranslation } from "react-i18next";

import {
  type Attempt,
  deleteWorkflowPinMutation,
  listWorkflowPinsOptions,
  putWorkflowPinMutation,
  useApiErrorText,
  type WorkflowNodeRunResponse,
  type WorkflowNodeStateResponse,
  type WorkflowRunResponse,
} from "@/shared/api";
import { useFormat } from "@/shared/i18n";
import { Button, CompactSelect, Disclosure } from "@/shared/ui";

import type { Graph, GraphNode } from "./graph";
import { Payload } from "./payload";
import { useRunErrorText } from "./problem-text";
import { WorkflowFileLinks } from "./resource-settings";
import { useNodeRuns } from "./run-data";

export type StepDataProps = {
  part: "input" | "output";
  node: GraphNode;
  workflowId: string;
  runId: string | null;
  /** What the run was started with. */
  run?: { graph: Graph; origins: WorkflowRunResponse["origins"] };
  /** How far the run got, for the steps before this one. */
  steps?: WorkflowNodeStateResponse[];
  /** The attempt on screen. */
  current?: Attempt | WorkflowNodeRunResponse;
  canPin: boolean;
  /** Offered while the steps before this one have no data yet. */
  runPrevious?: ReactNode;
  onLocate?: () => void;
  focus?: { revision: number; index: number; field?: (string | number)[] };
  binding?: { node_key?: string; port?: string; path?: (string | number)[] };
};
/** What a step received or gave in a run, with the pin that keeps its output for later test runs. */
export function StepData({
  part,
  node,
  workflowId,
  runId,
  run,
  steps,
  current,
  canPin,
  runPrevious,
  onLocate,
  focus,
  binding,
}: StepDataProps) {
  const { t } = useTranslation();
  const errorText = useApiErrorText();
  const runErrorText = useRunErrorText();
  const format = useFormat();
  const pins = useQuery(listWorkflowPinsOptions({ path: { workflow_id: workflowId } }));
  const pin = useMutation(putWorkflowPinMutation());
  const remove = useMutation(deleteWorkflowPinMutation());
  const [port, setPort] = useState("");
  const ports = Object.keys(current?.ports ?? {});
  const handle =
    port ||
    ports[0] ||
    steps?.find((step) => step.key === (current?.key ?? node.key))?.handle ||
    "out";
  const output = current?.ports[handle] ?? current?.outputs;
  const path = { workflow_id: workflowId, key: node.key, handle };
  const pinned = pins.data?.find((p) => p.key === node.key && p.handle === handle);
  const error = pin.error ?? remove.error ?? pins.error;
  const incoming = run?.graph.edges.filter((edge) => edge.target === node.key) ?? [];
  // Inside a container, a step reads the steps before it in the same item or round.
  const pass = current?.key.slice(0, current.key.lastIndexOf(":") + 1) ?? "";
  const before = useNodeRuns(
    runId,
    part === "input" ? [...new Set(incoming.map((edge) => pass + edge.source))] : [],
    steps,
  );
  const refresh = () => {
    void pins.refetch();
  };
  return (
    <section className="space-y-4 p-4 text-sm">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted">
        {t(`workflows.editor.${part}`)}
      </h3>
      {error ? (
        <p role="alert" className="text-danger">
          {errorText(error)}
        </p>
      ) : null}
      {part === "output" ? (
        <>
          {current?.error_code ? (
            <div role="alert" className="flex flex-col items-start gap-2 text-danger">
              <p>
                <TriangleAlert size={16} aria-hidden="true" className="inline" />{" "}
                {runErrorText({ code: current.error_code })}
                {current.error_message ? (
                  <span className="block text-xs text-muted">{current.error_message}</span>
                ) : null}
              </p>
              {onLocate ? (
                <Button size="sm" variant="secondary" onClick={onLocate}>
                  {t("workflows.editor.goTo")}
                </Button>
              ) : null}
            </div>
          ) : null}
          {ports.length > 1 ? (
            <CompactSelect
              className="self-start"
              label={t("workflows.editor.output")}
              value={handle}
              onChange={(e) => setPort(e.target.value)}
            >
              {ports.map((key) => (
                <option key={key} value={key}>
                  {t(`workflows.handles.${key}`, { defaultValue: key })}
                </option>
              ))}
            </CompactSelect>
          ) : null}
          {run?.origins[node.key]?.[handle] ? (
            <p className="text-xs text-muted">{t("workflows.canvas.reused")}</p>
          ) : null}
          {pinned ? (
            <p className="text-xs text-muted">
              {t("workflows.canvas.pinnedAt", { at: format.dateTime(pinned.updated_at) })}
            </p>
          ) : null}
          {pinned ? (
            <Button
              variant="secondary"
              disabled={remove.isPending}
              onClick={() => remove.mutate({ path }, { onSuccess: refresh })}
            >
              {t("workflows.editor.unpin")}
            </Button>
          ) : node.definition?.pinnable && output && current?.status === "succeeded" ? (
            <Button
              variant="secondary"
              disabled={pin.isPending || !canPin}
              onClick={() =>
                pin.mutate(
                  { path, body: { outputs: output, source_run_id: runId } },
                  { onSuccess: refresh },
                )
              }
            >
              {t("workflows.editor.pin")}
            </Button>
          ) : null}
          <WorkflowFileLinks value={output} />
          {current?.error_code && !Object.keys(output ?? {}).length ? null : (
            <Payload
              key={handle}
              value={output ?? (!runId ? pinned?.outputs : undefined)}
              source={node.key}
              port={handle}
            />
          )}
        </>
      ) : (
        <>
          {incoming.length ? null : <p className="text-muted">{t("workflows.canvas.noInput")}</p>}
          {before.size === 0 ? runPrevious : null}
          {incoming.map((edge) => {
            const upstream = before.get(pass + edge.source);
            const value =
              upstream?.ports[edge.handle] ??
              (upstream?.handle === edge.handle ? upstream.outputs : undefined);
            const bound = binding?.node_key === edge.source && binding.port === edge.handle;
            const step = run?.graph.nodes.find((n) => n.key === edge.source);
            return (
              <div key={JSON.stringify(edge)} className="flex flex-col gap-2">
                <h4 className="font-medium">
                  {step ? step.title || t(`workflows.nodes.${step.type}`) : edge.source}
                  {edge.handle === "out" ? null : (
                    <span className="text-muted">
                      {" · "}
                      {t(`workflows.handles.${edge.handle}`, { defaultValue: edge.handle })}
                    </span>
                  )}
                </h4>
                <Payload
                  key={bound ? focus?.revision : undefined}
                  focus={bound ? focus : undefined}
                  path={bound ? binding.path : undefined}
                  value={value}
                  source={edge.source}
                  port={edge.handle}
                />
              </div>
            );
          })}
          {current?.inputs ? (
            <Disclosure variant="inline" title={t("workflows.canvas.resolvedSettings")}>
              <Payload value={current.inputs} source="" port="in" />
            </Disclosure>
          ) : null}
        </>
      )}
    </section>
  );
}
