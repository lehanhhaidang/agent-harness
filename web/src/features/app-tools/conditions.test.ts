import { describe, expect, it } from "vitest";

import type { SchemaField } from "@/features/tools";

import { operatorsFor, toDraft, toMode } from "./conditions";

function field(path: string, kind: SchemaField["kind"]): SchemaField {
  return { path, kind, description: "", required: false, options: [] };
}

const FIELDS = [field("amount", "number"), field("to", "list"), field("urgent", "boolean")];

describe("conditions", () => {
  it("saves values with the type of the argument and reads them back", () => {
    const saved = {
      mode: "approval",
      condition: {
        match: "all",
        rules: [
          { argument: "amount", operator: ">", value: 100 },
          { argument: "amount", operator: "in", value: [1, 2.5] },
          { argument: "to", operator: "not_ends_with", value: "@example.com" },
          { argument: "urgent", operator: "=", value: true },
          { argument: "to", operator: "is_empty", value: null },
        ],
      },
    } as const;

    expect(
      toMode(toDraft({ ...saved, condition: structuredClone(saved.condition) as never }), FIELDS),
    ).toEqual(saved);
  });

  it("does not save a rule without a usable value", () => {
    const draft = toDraft({ mode: "approval" });
    const rule = { key: 0, argument: "amount", operator: ">", value: "many" } as const;

    expect(toMode(draft, FIELDS)).toEqual({ mode: "approval" });
    expect(toMode({ ...draft, conditional: true }, FIELDS)).toBeNull();
    expect(toMode({ ...draft, conditional: true, rules: [rule] }, FIELDS)).toBeNull();
    expect(
      toMode({ ...draft, conditional: true, rules: [{ ...rule, value: " " }] }, FIELDS),
    ).toBeNull();
  });

  it("offers only operators that fit, and blocks a role nobody decided about", () => {
    expect(operatorsFor(FIELDS[2])).toEqual(["=", "!="]);
    expect(operatorsFor(FIELDS[1])).not.toContain(">");
    expect(toDraft(undefined).mode).toBe("blocked");
  });
});
