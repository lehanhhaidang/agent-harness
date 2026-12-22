"use client";

import "./node-effects.css";

import type { NodeKind } from "./graph";

type ActiveState = "running" | "waiting" | "succeeded" | "failed" | "skipped" | undefined;

const RECT_PROPS = {
  x: 1,
  y: 1,
  width: 198,
  height: 56,
  rx: 7,
  pathLength: 100,
  vectorEffect: "non-scaling-stroke" as const,
};

const SPLIT_PATHS: Record<"knowledge" | "condition" | "send", { top: string; bottom: string }> = {
  knowledge: {
    top: "M 1 29 L 1 9 Q 1 1 9 1 L 191 1 Q 199 1 199 9 L 199 29",
    bottom: "M 1 29 L 1 49 Q 1 57 9 57 L 191 57 Q 199 57 199 49 L 199 29",
  },
  condition: {
    top: "M 1 29 L 1 9 Q 1 1 9 1 L 191 1 Q 199 1 199 9 L 199 20",
    bottom: "M 1 29 L 1 49 Q 1 57 9 57 L 191 57 Q 199 57 199 49 L 199 38",
  },
  send: {
    top: "M 1 29 L 1 9 Q 1 1 9 1 L 191 1 Q 199 1 199 9 L 199 29",
    bottom: "M 1 29 L 1 49 Q 1 57 9 57 L 191 57 Q 199 57 199 49 L 199 29",
  },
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
  const paths = SPLIT_PATHS[kind];
  const classes = SPLIT_CLASSES[kind];
  return (
    <div className="wf-fx" data-effect-kind={kind} aria-hidden="true">
      <svg className="wf-fx-svg" viewBox="0 0 200 58" preserveAspectRatio="none">
        <rect
          className="wf-fx-track"
          x={1}
          y={1}
          width={198}
          height={56}
          rx={7}
          vectorEffect="non-scaling-stroke"
        />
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
  return (
    <div className="wf-fx" data-effect-kind={kind} aria-hidden="true">
      {spec.ripple ? <div className={`wf-fx-ripple ${spec.ripple}`} /> : null}
      <svg className="wf-fx-svg" viewBox="0 0 200 58" preserveAspectRatio="none">
        <rect
          className="wf-fx-track"
          x={1}
          y={1}
          width={198}
          height={56}
          rx={7}
          vectorEffect="non-scaling-stroke"
        />
        {spec.glow ? <rect className={`wf-fx-beam-glow ${spec.glow}`} {...RECT_PROPS} /> : null}
        {spec.strokes.map((strokeClass) => (
          <rect key={strokeClass} className={`wf-fx-beam ${strokeClass}`} {...RECT_PROPS} />
        ))}
      </svg>
    </div>
  );
}
