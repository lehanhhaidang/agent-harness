import { describe, expect, it } from "vitest";

import {
  draftSchema,
  sampleProblem,
  schemaProblem,
  structuredPaths,
  transformProblems,
} from "./transform-config";

describe("Structured workflow settings", () => {
  const rows = [
    { id: "A", score: 80 },
    { id: "B", score: 95 },
  ];
  const schema = draftSchema({ rows });
  it("offers output paths before a model request", () => {
    expect(schemaProblem(schema)).toBeNull();
    expect(structuredPaths({ structured: { output_schema: schema } })).toContain(
      "structured.rows.0.score",
    );
    expect(
      structuredPaths({ structured: { mode: "item", output_schema: draftSchema(rows[0]) } }),
    ).toContain("structured.0.id");
    expect(structuredPaths({})).toEqual([]);
  });
  it("reports the invalid item without coercing a number-like string", () => {
    expect(sampleProblem(schema, { rows })).toBeNull();
    expect(sampleProblem(schema, { rows: [rows[0], { id: "B", score: "95" }] })).toBe(
      "/rows/1/score",
    );
    expect(sampleProblem(draftSchema({ "a/b~c": 1 }), {})).toBe("/a~1b~0c");
  });
  it("rejects unsupported schema features and invalid numeric constraints", () => {
    expect(schemaProblem({ ...schema, $ref: "https://example.org" })).toBe("/$ref");
    expect(schemaProblem({ ...schema, required: ["rows", "rows"] })).toBe("/required");
    expect(
      schemaProblem({ type: "object", properties: { score: { type: "number", maximum: "100" } } }),
    ).toBe("/properties/score/maximum");
    expect(sampleProblem({ type: "integer", minimum: 0, maximum: 100 }, 101)).toBe("/");
    expect(sampleProblem({ type: ["integer", "null"], enum: [1, 2] }, null)).toBe("/");
  });
  it("requires an upstream array when scoring by item", () => {
    for (const kind of ["agent", "llm"]) {
      expect(
        transformProblems(kind, { structured: { mode: "item", output_schema: schema } }),
      ).toEqual([["structured", "unsupported_schema"]]);
    }
  });
});

describe("Collection settings", () => {
  const source = { node_key: "a", port: "out", path: ["items"] };
  it("accepts zero as a limit, rejects negative values and incomplete keys", () => {
    expect(transformProblems("limit", { source, limit: 0 })).toEqual([]);
    expect(transformProblems("limit", { source, limit: -1 })).toEqual([["limit", "invalid_limit"]]);
    expect(transformProblems("sort", { source, keys: [{ path: [] }] })).toEqual(["keys"]);
    expect(
      transformProblems("edit_fields", { source, fields: [{ action: "copy", path: ["id"] }] }),
    ).toEqual(["fields"]);
  });
});
