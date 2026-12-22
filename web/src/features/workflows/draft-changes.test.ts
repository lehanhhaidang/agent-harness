import { expect, it } from "vitest";

import { draftChanges } from "./draft-changes";
import type { Graph, GraphNode } from "./graph";

const step = (key: string, extra: Partial<GraphNode> = {}): GraphNode => ({
  key,
  type: "tool",
  version: 1,
  title: key,
  position: { x: 0, y: 0 },
  settings: { tool: "crawl", arguments: { days: 1, words: ["ai"] } },
  ...extra,
});
const published: Graph = {
  version: 1,
  nodes: [step("crawl"), step("report")],
  edges: [{ source: "crawl", handle: "out", target: "report" }],
};

it("finds nothing when only the layout, the notes or the order of keys differ", () => {
  const draft: Graph = {
    version: 1,
    nodes: [
      step("crawl", {
        position: { x: 90, y: 40 },
        size: { width: 500, height: 300 },
        disabled: false,
        parent: null,
        settings: { arguments: { words: ["ai"], days: 1 }, tool: "crawl" },
      }),
      step("report"),
    ],
    edges: [{ source: "crawl", handle: "out", target: "report", target_port: "in" }],
    notes: [{ x: 0, y: 0, text: "hi" }],
  };
  expect(draftChanges(published, draft).count).toBe(0);
});

it("names the exact values that changed in a step", () => {
  const draft: Graph = {
    ...published,
    nodes: [
      step("crawl", {
        title: "Crawl",
        disabled: true,
        settings: { tool: "crawl", arguments: { days: 7, words: ["ai"] } },
      }),
      step("report"),
    ],
  };
  const changes = draftChanges(published, draft);
  expect(changes.count).toBe(1);
  expect(changes.changed[0]?.values).toEqual([
    { path: ["title"], before: "crawl", after: "Crawl" },
    { path: ["disabled"], before: false, after: true },
    { path: ["arguments", "days"], before: 1, after: 7 },
  ]);
});

it("lists steps and connections that came or went", () => {
  const draft: Graph = {
    version: 1,
    nodes: [step("crawl"), step("send")],
    edges: [{ source: "crawl", handle: "out", target: "send" }],
  };
  const changes = draftChanges(published, draft);
  expect(changes.added.map((node) => node.key)).toEqual(["send"]);
  expect(changes.removed.map((node) => node.key)).toEqual(["report"]);
  expect(changes.connected).toEqual(draft.edges);
  expect(changes.disconnected).toEqual(published.edges);
  expect(changes.count).toBe(4);
});
