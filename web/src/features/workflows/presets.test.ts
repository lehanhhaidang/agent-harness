import { expect, it } from "vitest";

import en from "@/shared/i18n/locales/en/workflow-forms.json";
import vi from "@/shared/i18n/locales/vi/workflow-forms.json";

import { checkGraph } from "./checks";
import type { Graph } from "./graph";
import { matchingPresets, PRESETS } from "./presets";

it.each(PRESETS)("$id is a request that only waits for its credential", (preset) => {
  const node = (key: string, type: "start" | "http_request" | "end", settings = {}) => ({
    key,
    type,
    version: type === "http_request" ? 2 : 1,
    title: "",
    position: { x: 0, y: 0 },
    settings,
  });
  const graph = {
    version: 1,
    nodes: [
      node("start", "start"),
      node("call", "http_request", preset.settings()),
      node("end", "end"),
    ],
    edges: [
      { source: "start", handle: "out", target: "call" },
      { source: "call", handle: "out", target: "end" },
    ],
  } as Graph;

  const settings = checkGraph(graph).map((problem) => problem.setting);
  expect(settings).toEqual(preset.needsCredential ? ["credential_id"] : []);
  expect(new URL(String(preset.settings().url)).protocol).toBe("https:");
});

it("describes every preset in both languages", () => {
  const ids = PRESETS.map((preset) => preset.id).toSorted();
  for (const words of [en, vi])
    expect(Object.keys(words.workflows.presets.items).toSorted()).toEqual(ids);
});

it("finds a preset by its service or what it is for", () => {
  const found = (query: string) =>
    matchingPresets(query, (id) => en.workflows.presets.items[id].title).map((p) => p.id);
  expect(found("ticket")).toEqual(["github_issue"]);
  expect(found("ohlc")).toContain("binance_candles");
  expect(found("")).toHaveLength(PRESETS.length);
  expect(found("nothing like this")).toEqual([]);
});
