import { describe, expect, it } from "vitest";
import { validRule } from "./checks";
import { parsePath } from "./paths";
import { draftFields } from "./rule-settings";
import { palette } from "./graph";
import type { NodeDefinitionResponse } from "@/shared/api";

describe("workflow registry", () => {
  it("distinguishes keys containing dots and numeric indexes", () => {
    expect(parsePath("json.rows.0.hiring\\.score.\\0")).toEqual([
      "json",
      "rows",
      0,
      "hiring.score",
      "0",
    ]);
  });
  it("handles an escaped backslash before a separator", () => {
    expect(parsePath("a\\\\.b")).toEqual(["a\\", "b"]);
  });
  it("opens an incomplete draft without writing over it", () => {
    const draft = {};
    expect(draftFields(draft).source.path).toEqual([]);
    expect(draftFields({ rules: [{}] }).rules[0]?.path).toEqual([]);
    expect(draft).toEqual({});
  });
  it("checks both the catalog operator and operand type", () => {
    const rule = { kind: "number", operator: "ge", path: ["score"], value: 75 };
    const ops = { number: ["ge"] };
    expect(validRule(rule, ops)).toBe(true);
    expect(validRule({ ...rule, value: "75" }, ops)).toBe(false);
    expect(validRule({ ...rule, operator: "contains" }, ops)).toBe(false);
  });
  it("lists a catalog entry once regardless of aliases and versions", () => {
    const def = { type: "filter", group: "data", aliases: ["where"] } as NodeDefinitionResponse;
    expect(
      palette([
        { ...def, version: 1 },
        { ...def, version: 2 },
      ]),
    ).toEqual([{ group: "data", kinds: ["filter"] }]);
  });
});
