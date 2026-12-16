import { readFileSync } from "node:fs";
import { resolve } from "node:path";

import { describe, expect, it } from "vitest";

import { checkGraph, type Problem } from "./checks";
import type { Graph } from "./graph";

/** The cases the API runs too (`api/tests/unit/domain/workflows/test_shared_cases.py`): both must agree. */
const cases = JSON.parse(
  readFileSync(resolve(__dirname, "../../../../api/tests/fixtures/workflow_checks.json"), "utf8"),
) as { cases: { name: string; graph: Graph; problems: Problem[] }[] };

const sorted = (problems: Problem[]) =>
  problems.map((p) => `${p.code}|${p.node ?? ""}|${p.setting ?? ""}`).sort();

describe("workflow checks match the API", () => {
  it.each(cases.cases.map((item) => [item.name, item] as const))("%s", (_, item) => {
    expect(sorted(checkGraph(item.graph))).toEqual(sorted(item.problems));
  });
});
