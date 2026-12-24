import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { checkGraph, type Problem } from "./checks";
import { CAN_FAIL, CONTAINERS, type Graph } from "./graph";

/** The cases the API runs too (`api/tests/unit/domain/workflows/test_shared_cases.py`): both must agree. */
const cases = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../api/tests/fixtures/workflow_checks.json"), "utf8"),
) as {
  outputs: Record<string, string[]>;
  can_fail: Record<string, boolean>;
  containers: Record<string, number>;
  services: Record<string, unknown>;
  cases: { name: string; graph: Graph; problems: Problem[] }[];
};

const sorted = (problems: Problem[]) =>
  problems.map((p) => `${p.code}|${p.node ?? ""}|${p.setting ?? ""}`).sort();

describe("workflow checks match the API", () => {
  it("knows which steps have an error branch", () => {
    expect(CAN_FAIL).toEqual(cases.can_fail);
    expect(CONTAINERS).toEqual(cases.containers);
  });

  it.each(cases.cases.map((item) => [item.name, item] as const))("%s", (_, item) => {
    for (const node of item.graph.nodes)
      node.definition = {
        outputs: cases.outputs[node.type],
        service: cases.services[node.type],
      } as typeof node.definition;
    expect(sorted(checkGraph(item.graph))).toEqual(sorted(item.problems));
  });
});
