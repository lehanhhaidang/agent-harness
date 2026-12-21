// @vitest-environment jsdom
import { ReactFlowProvider, type NodeProps } from "@xyflow/react";
import { cleanup, render } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import { type FlowNode, type NodeKind, STARTER_SETTINGS } from "./graph";
import { NodeCard, type NodeState, type StepData } from "./node-card";

afterEach(cleanup);

type CardProps = NodeProps<FlowNode & { data: StepData }>;

function renderCard(kind: NodeKind, state?: NodeState) {
  const props: CardProps = {
    id: kind,
    type: "step",
    selected: false,
    dragging: false,
    zIndex: 0,
    isConnectable: true,
    positionAbsoluteX: 0,
    positionAbsoluteY: 0,
    draggable: true,
    selectable: true,
    deletable: kind !== "start",
    data: {
      node: {
        key: kind,
        type: kind,
        title: "",
        position: { x: 0, y: 0 },
        settings: STARTER_SETTINGS[kind],
      },
      state,
    },
  };
  return render(
    <ReactFlowProvider>
      <I18nextProvider i18n={createI18n("en")}>
        <NodeCard {...props} />
      </I18nextProvider>
    </ReactFlowProvider>,
  );
}

describe("NodeCard running effects", () => {
  it.each(Object.keys(STARTER_SETTINGS) as NodeKind[])(
    "renders a decorative perimeter effect for %s while running or waiting",
    (kind) => {
      for (const state of ["running", "waiting"] as const) {
        cleanup();
        const { container } = renderCard(kind, state);
        const card = container.querySelector<HTMLElement>(".wf-node");
        const effect = container.querySelector<HTMLElement>("[data-effect-kind]");

        expect(card?.dataset.kind).toBe(kind);
        expect(card?.dataset.state).toBe(state);
        expect(card?.dataset.active).toBe("true");
        expect(card?.className).not.toContain("animate-pulse");
        expect(effect?.dataset.effectKind).toBe(kind);
        expect(effect?.getAttribute("aria-hidden")).toBe("true");
      }
    },
  );

  it("omits the perimeter effect for idle, succeeded, failed, and skipped states", () => {
    for (const state of [undefined, "succeeded", "failed", "skipped"] as const) {
      cleanup();
      const { container } = renderCard("agent", state);
      const card = container.querySelector<HTMLElement>(".wf-node");
      expect(card?.dataset.active).toBeUndefined();
      expect(container.querySelector("[data-effect-kind]")).toBeNull();
    }
  });
});
