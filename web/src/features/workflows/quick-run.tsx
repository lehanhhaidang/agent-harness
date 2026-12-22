"use client";

import { useMutation } from "@tanstack/react-query";
import { type ReactNode, useRef, useState } from "react";

import {
  apiErrorCode,
  type DraftTest,
  type Plan,
  planWorkflowTestMutation,
  runWorkflowTestMutation,
} from "@/shared/api";
import { Button, type ButtonVariant } from "@/shared/ui";

import type { Graph } from "./graph";
import { asksInput, RunStageDialog, type Stage } from "./quick-run-dialog";

export type QuickRunOptions = {
  workflowId: string;
  /** When the draft was saved: the run is refused if it changed since. */
  revision: string;
  /** The graph on the canvas, so the inputs asked are the ones just drawn. */
  graph: Graph;
  onStarted: (runId: string) => void;
};

/**
 * Runs the draft, or one step of it, in one click. A dialog opens only when there is something to decide: Start needs
 * input, a step would really send or change something, or the run was refused.
 */
export function useQuickRun({ workflowId, revision, graph, onStarted }: QuickRunOptions) {
  const plan = useMutation(planWorkflowTestMutation());
  const start = useMutation(runWorkflowTestMutation());
  const [stage, setStage] = useState<Stage | null>(null);
  const busy = useRef(false);
  const startNode = graph.nodes.find((node) => node.type === "start");
  const path = { workflow_id: workflowId };

  /** One request at a time, however fast the button is pressed. */
  async function once(work: () => Promise<unknown>) {
    if (busy.current) return;
    busy.current = true;
    try {
      await work();
    } finally {
      busy.current = false;
    }
  }

  async function launch(request: DraftTest, chosen: Plan) {
    const body = {
      ...request,
      plan_id: chosen.plan_id,
      confirm_actions: chosen.needs_confirmation,
    };
    const result = await start.mutateAsync({ path, body });
    setStage(null);
    onStarted(result.run_id);
  }

  async function prepare(request: DraftTest, typed: boolean) {
    const target = request.target ?? undefined;
    start.reset();
    try {
      const found = await plan.mutateAsync({ path, body: request });
      const starts = found.steps.some(
        (step) => step.key === startNode?.key && step.source === "execute",
      );
      if (!typed && starts && startNode && asksInput(startNode)) {
        setStage({ kind: "input", target });
      } else if (found.needs_confirmation) {
        setStage({ kind: "confirm", target, request, plan: found });
      } else {
        await launch(request, found);
      }
    } catch (error) {
      // Start's required fields are missing: ask for them instead of showing an error.
      if (!typed && apiErrorCode(error) === "invalid_inputs") plan.reset();
      setStage({ kind: "input", target });
    }
  }

  const requestFor = (target?: string, extra: Partial<DraftTest> = {}): DraftTest => ({
    request_id: crypto.randomUUID(),
    expected_draft_updated_at: revision,
    mode: target ? "node" : "workflow",
    target,
    ...extra,
  });

  const pending = plan.isPending || start.isPending;
  const failure = start.error ?? plan.error;
  const dialog: ReactNode = stage ? (
    <RunStageDialog
      stage={stage}
      graph={graph}
      workflowId={workflowId}
      startNode={startNode}
      pending={pending}
      failure={failure}
      onClose={() => {
        setStage(null);
        plan.reset();
        start.reset();
      }}
      onInput={(extra) => void once(() => prepare(requestFor(stage.target, extra), true))}
      onConfirm={() => {
        if (stage.kind !== "confirm") return;
        // The dialog shows why a run was refused, so the error itself needs no handling here.
        void once(() => launch(stage.request, stage.plan).catch(() => undefined));
      }}
    />
  ) : null;

  return {
    run: (target?: string) => void once(() => prepare(requestFor(target), false)),
    pending,
    dialog,
  };
}

/** The button that runs the draft or one step of it. */
export function RunDialog({
  target,
  disabled,
  variant = "secondary",
  children,
  ...options
}: QuickRunOptions & {
  target?: string;
  /** While the draft is saving: the run would start from the draft before the last change. */
  disabled: boolean;
  variant?: ButtonVariant;
  children: ReactNode;
}) {
  const { run, pending, dialog } = useQuickRun(options);
  return (
    <>
      <Button variant={variant} disabled={disabled || pending} onClick={() => run(target)}>
        {children}
      </Button>
      {dialog}
    </>
  );
}
