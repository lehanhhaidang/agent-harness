import { describe, expect, it } from "vitest";

import { fromFlow, type Graph, handlesOf, inputsOf, newKey, toFlow, variablesFor } from "./graph";

const node = (key: string, type: Graph["nodes"][number]["type"], settings = {}) => ({
  version: 1,
  key,
  type,
  title: "",
  position: { x: 0, y: 0 },
  settings,
});

const graph: Graph = {
  version: 1,
  nodes: [
    node("start", "start", { inputs: { properties: { topic: { type: "string" } } } }),
    node("ask", "llm", { on_error: "branch" }),
    node("end", "end"),
  ],
  edges: [
    { source: "start", handle: "out", target: "ask" },
    { source: "ask", handle: "out", target: "end" },
  ],
};

describe("workflow graph", () => {
  it("gives each node its output handles", () => {
    expect(handlesOf(node("if", "condition"))).toEqual(["true", "false"]);
    expect(handlesOf(node("ok", "ask", { kind: "approval" }))).toEqual(["approved", "rejected"]);
    expect(handlesOf(graph.nodes[1]!)).toEqual(["out", "error"]);
    expect(handlesOf(node("end", "end"))).toEqual([]);
  });

  it("lists only upstream variables", () => {
    expect(variablesFor(graph, "end")).toContain("ask.error.code");
    expect(variablesFor(graph, "ask")).toContain("start.inputs.topic");
    expect(variablesFor(graph, "ask")).not.toContain("ask.text");
  });

  it("makes unused keys and round-trips through the canvas", () => {
    expect(newKey("llm", ["llm", "llm_2"])).toBe("llm_3");
    const flow = toFlow(graph);
    expect(fromFlow(flow.nodes, flow.edges)).toEqual(graph);
  });
});

it("uses registered ports instead of guessing by node type", () => {
  const item = {
    ...node("v2", "template"),
    definition: {
      input_ports: ["primary", "secondary"],
      output_ports: ["first", "second"],
    } as Graph["nodes"][number]["definition"],
  };
  expect(inputsOf(item)).toEqual(["primary", "secondary"]);
  expect(handlesOf(item)).toEqual(["first", "second"]);
});
