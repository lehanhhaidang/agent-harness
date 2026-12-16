// @vitest-environment jsdom
import { act, renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";

import type { Graph, GraphNode } from "./graph";
import type { ServerCheck } from "./use-autosave";
import { useWorkflowProblems } from "./use-workflow-problems";

const node = (
  key: string,
  type: GraphNode["type"],
  settings: Record<string, unknown> = {},
): GraphNode => ({
  key,
  type,
  title: "",
  position: { x: 0, y: 0 },
  settings,
});

const graphWith = (step: GraphNode, ...more: GraphNode[]): Graph => ({
  nodes: [node("start", "start"), step, node("end", "end"), ...more],
  edges: [
    { source: "start", handle: "out", target: step.key },
    { source: step.key, handle: "out", target: "end" },
  ],
});

const shown = (result: { current: ReturnType<typeof useWorkflowProblems> }, key: string) =>
  result.current.shownFor(key).map((problem) => `${problem.code}:${problem.setting}`);

describe("when workflow problems show", () => {
  it("lists every problem at once but shows none on a step nobody filled in yet", () => {
    const { result } = renderHook(() =>
      useWorkflowProblems(graphWith(node("t", "template", { text: "" })), null),
    );
    expect(result.current.all.map((p) => p.code)).toEqual(["setting_required"]);
    expect(shown(result, "t")).toEqual([]);
    expect(result.current.marked.size).toBe(0);
  });

  it("shows a setting's problem once left, and clears it as soon as the value is valid", () => {
    const { result, rerender } = renderHook(({ graph }) => useWorkflowProblems(graph, null), {
      initialProps: { graph: graphWith(node("t", "template", { text: "" })) },
    });
    act(() => result.current.leave("t", "text"));
    expect(shown(result, "t")).toEqual(["setting_required:text"]);
    rerender({ graph: graphWith(node("t", "template", { text: "H" })) });
    expect(shown(result, "t")).toEqual([]);
  });

  it("shows and marks every problem after a publish attempt, but not on steps added afterwards", () => {
    const { result, rerender } = renderHook(({ graph }) => useWorkflowProblems(graph, null), {
      initialProps: { graph: graphWith(node("t", "template", { text: "" })) },
    });
    act(() => result.current.attempt());
    expect(shown(result, "t")).toEqual(["setting_required:text"]);
    expect([...result.current.marked]).toEqual(["t"]);
    rerender({
      graph: graphWith(
        node("t", "template", { text: "" }),
        node("later", "template", { text: "" }),
      ),
    });
    expect(shown(result, "later")).toEqual([]);
    expect(result.current.marked.has("later")).toBe(false);
  });

  it("keeps a problem only the API finds while its setting is unchanged", () => {
    const schedule = (cron: string) =>
      node("start", "start", { schedule: { cron, timezone: "UTC" } });
    const graphOf = (cron: string): Graph => ({
      nodes: [schedule(cron), node("end", "end")],
      edges: [{ source: "start", handle: "out", target: "end" }],
    });
    const server: ServerCheck = {
      graph: graphOf("bad"),
      problems: [{ code: "invalid_cron", node: "start", setting: "schedule" }],
    };
    const { result, rerender } = renderHook(({ graph }) => useWorkflowProblems(graph, server), {
      initialProps: { graph: graphOf("bad") },
    });
    expect(result.current.all.map((p) => p.code)).toEqual(["invalid_cron"]);
    rerender({ graph: graphOf("0 9 * * *") });
    expect(result.current.all).toEqual([]);
  });
});
