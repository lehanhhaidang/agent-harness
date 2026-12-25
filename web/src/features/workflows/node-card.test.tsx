// @vitest-environment jsdom
import { ReactFlowProvider, type NodeProps } from "@xyflow/react";
import { cleanup, render } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import { type FlowNode, type NodeKind, STARTER_SETTINGS } from "./graph";
import { CanvasViewProvider, type NodeState, type StepStatus } from "./canvas-context";
import { cardStatus, NodeCard } from "./node-card";

afterEach(cleanup);

type CardProps = NodeProps<FlowNode>;

function renderCard(kind: NodeKind, state?: NodeState, title = "") {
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
        title,
        position: { x: 0, y: 0 },
        settings: STARTER_SETTINGS[kind],
      },
    },
  };
  return render(
    <ReactFlowProvider>
      <I18nextProvider i18n={createI18n("en")}>
        <CanvasViewProvider value={{ steps: new Map([[kind, { state }]]), edges: new Map() }}>
          <NodeCard {...props} />
        </CanvasViewProvider>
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
        expect(card?.dataset.status).toBe(state);
        expect(card?.dataset.active).toBe("true");
        expect(card?.className).not.toContain("animate-pulse");
        expect(effect?.dataset.effectKind).toBe(kind);
        expect(effect?.getAttribute("aria-hidden")).toBe("true");
      }
    },
  );

  it("omits the perimeter effect for idle, succeeded, failed, and skipped states", () => {
    for (const state of [undefined, "succeeded", "failed", "skipped", "stopped"] as const) {
      cleanup();
      const { container } = renderCard("agent", state);
      const card = container.querySelector<HTMLElement>(".wf-node");
      expect(card?.dataset.active).toBeUndefined();
      expect(container.querySelector("[data-effect-kind]")).toBeNull();
    }
  });
});

it.each<[StepStatus, string]>([
  [{ state: "failed", problem: true }, "invalid"],
  [{ state: "failed", stale: true }, "failed"],
  [{ state: "succeeded", stale: true, pinned: true }, "stale"],
  [{ state: "succeeded", pinned: true }, "pinned"],
  [{ stale: true }, "idle"],
])("shows the most urgent status of %o", (step, expected) => {
  expect(cardStatus(step)).toBe(expected);
});

it("names its status and says what the step does", () => {
  const { getByRole, getByText } = renderCard("limit", "succeeded");
  expect(getByRole("img", { name: "Succeeded" })).toBeTruthy();
  expect(getByText("10 items")).toBeTruthy();
});

describe("NodeCard type", () => {
  it("names the type under a title of its own, and only once without one", () => {
    const named = renderCard("extract_from_file", undefined, "Candidate profile");
    expect(named.container.textContent).toContain("Candidate profile");
    expect(named.container.textContent).toContain("Extract from file");
    cleanup();
    const plain = renderCard("extract_from_file");
    expect(plain.container.textContent?.match(/Extract from file/g)).toHaveLength(1);
  });
});
