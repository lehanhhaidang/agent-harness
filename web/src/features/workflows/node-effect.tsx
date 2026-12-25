"use client";

import "./node-effects.css";

import type { NodeKind } from "./graph";

type ActiveState =
  | "running"
  | "waiting"
  | "succeeded"
  | "failed"
  | "skipped"
  | "stopped"
  | undefined;

/** The card's outline inside a 100x100 box: Start is rounded on its left side, every other card evenly. */
const BOX = "M 9 1 L 91 1 Q 99 1 99 9 L 99 91 Q 99 99 91 99 L 9 99 Q 1 99 1 91 L 1 9 Q 1 1 9 1 Z";
const TRIGGER_BOX =
  "M 37 1 L 91 1 Q 99 1 99 9 L 99 91 Q 99 99 91 99 L 37 99 Q 1 99 1 63 L 1 37 Q 1 1 37 1 Z";
const VIEW_BOX = "0 0 100 100";
/** From the input on the left to the outputs on the right, over the top and under the bottom. */
const SPLIT_PATHS = {
  top: "M 1 50 L 1 9 Q 1 1 9 1 L 91 1 Q 99 1 99 9 L 99 50",
  bottom: "M 1 50 L 1 91 Q 1 99 9 99 L 91 99 Q 99 99 99 91 L 99 50",
};

const SPLIT_CLASSES: Record<"knowledge" | "condition" | "send", { top: string; bottom: string }> = {
  knowledge: { top: "wf-fx-kb-sweep", bottom: "wf-fx-kb-sweep" },
  condition: { top: "wf-fx-cond-branch", bottom: "wf-fx-cond-branch-alt" },
  send: { top: "wf-fx-send-stream", bottom: "wf-fx-send-stream" },
};

const PERIMETER_SPECS: Partial<
  Record<
    Exclude<NodeKind, "agent" | "llm" | "knowledge" | "condition" | "send">,
    { ripple?: string; glow?: string; strokes: string[] }
  >
> = {
  filter: { strokes: ["wf-fx-tool-dashes", "wf-fx-tool-accent"] },
  start: { ripple: "wf-fx-start-ripple", glow: "wf-fx-start-beam", strokes: ["wf-fx-start-beam"] },
  tool: { glow: "wf-fx-tool-accent", strokes: ["wf-fx-tool-dashes", "wf-fx-tool-accent"] },
  for_each: {
    glow: "wf-fx-foreach-train",
    strokes: ["wf-fx-foreach-train", "wf-fx-foreach-lead"],
  },
  loop: { glow: "wf-fx-loop-arc", strokes: ["wf-fx-loop-arc"] },
  ask: { ripple: "wf-fx-ask-pulse", glow: "wf-fx-ask-wave", strokes: ["wf-fx-ask-wave"] },
  template: { glow: "wf-fx-tpl-cursor", strokes: ["wf-fx-tpl-dots", "wf-fx-tpl-cursor"] },
  end: { glow: "wf-fx-end-seal", strokes: ["wf-fx-end-seal"] },
};

/** Whether a node displays its perimeter motion overlay (background agent runs, loops, and approvals also report `waiting`). */
export function isNodeEffectActive(state: ActiveState): boolean {
  return state === "running" || state === "waiting";
}

/** Decorative per-kind perimeter effect mounted while a node is actively running or waiting. */
export function NodeEffect({ kind }: { kind: NodeKind }) {
  if (kind === "agent" || kind === "llm") return <ConicEffect kind={kind} />;
  if (kind === "knowledge" || kind === "condition" || kind === "send") {
    return <SplitPathEffect kind={kind} />;
  }
  return <PerimeterEffect kind={kind} />;
}

function ConicEffect({ kind }: { kind: "agent" | "llm" }) {
  return (
    <div className="wf-fx" data-effect-kind={kind} aria-hidden="true">
      <div className={`wf-fx-conic-glow wf-fx-${kind}-glow`} />
      <div className={`wf-fx-conic-ring wf-fx-${kind}-ring`} />
    </div>
  );
}

function SplitPathEffect({ kind }: { kind: "knowledge" | "condition" | "send" }) {
  const paths = SPLIT_PATHS;
  const classes = SPLIT_CLASSES[kind];
  return (
    <div className="wf-fx" data-effect-kind={kind} aria-hidden="true">
      <svg className="wf-fx-svg" viewBox={VIEW_BOX} preserveAspectRatio="none">
        <path className="wf-fx-track" d={BOX} vectorEffect="non-scaling-stroke" />
        <path
          className={`wf-fx-beam-glow ${classes.top}`}
          d={paths.top}
          pathLength={100}
          vectorEffect="non-scaling-stroke"
        />
        <path
          className={`wf-fx-beam-glow ${classes.bottom}`}
          d={paths.bottom}
          pathLength={100}
          vectorEffect="non-scaling-stroke"
        />
        <path
          className={`wf-fx-beam ${classes.top}`}
          d={paths.top}
          pathLength={100}
          vectorEffect="non-scaling-stroke"
        />
        <path
          className={`wf-fx-beam ${classes.bottom}`}
          d={paths.bottom}
          pathLength={100}
          vectorEffect="non-scaling-stroke"
        />
      </svg>
    </div>
  );
}

function PerimeterEffect({
  kind,
}: {
  kind: Exclude<NodeKind, "agent" | "llm" | "knowledge" | "condition" | "send">;
}) {
  const spec = PERIMETER_SPECS[kind] ?? { strokes: ["wf-fx-tool-dashes"] };
  const outline = {
    d: kind === "start" ? TRIGGER_BOX : BOX,
    pathLength: 100,
    vectorEffect: "non-scaling-stroke" as const,
  };
  return (
    <div className="wf-fx" data-effect-kind={kind} aria-hidden="true">
      {spec.ripple ? <div className={`wf-fx-ripple ${spec.ripple}`} /> : null}
      <svg className="wf-fx-svg" viewBox={VIEW_BOX} preserveAspectRatio="none">
        <path className="wf-fx-track" d={outline.d} vectorEffect="non-scaling-stroke" />
        {spec.glow ? <path className={`wf-fx-beam-glow ${spec.glow}`} {...outline} /> : null}
        {spec.strokes.map((strokeClass) => (
          <path key={strokeClass} className={`wf-fx-beam ${strokeClass}`} {...outline} />
        ))}
      </svg>
    </div>
  );
}
