import { describe, expect, it } from "vitest";

import { readArguments, schemaFields } from "./schema-fields";

const SCHEMA = {
  type: "object",
  required: ["to", "body"],
  properties: {
    to: { type: "array", items: { type: "string" }, description: "Who gets it" },
    limit: { anyOf: [{ type: "integer" }, { type: "null" }] },
    mode: { $ref: "#/$defs/Mode" },
    body: {
      type: "object",
      required: ["amount"],
      properties: { amount: { type: "number" }, urgent: { type: "boolean" }, extra: {} },
    },
  },
  $defs: { Mode: { type: "string", enum: ["fast", "slow"] } },
};

describe("schemaFields", () => {
  it("opens objects and follows references and optional values", () => {
    const fields = schemaFields(SCHEMA).map((f) => [f.path, f.kind, f.required]);

    expect(fields).toEqual([
      ["to", "list", true],
      ["limit", "integer", false],
      ["mode", "enum", false],
      ["body.amount", "number", true],
      ["body.urgent", "boolean", false],
      ["body.extra", "json", false],
    ]);
    expect(schemaFields(null)).toEqual([]);
  });
});

describe("readArguments", () => {
  it("builds typed arguments and leaves blank ones out", () => {
    const values = {
      to: "a@x.io\n\n b@x.io ",
      limit: "",
      "body.amount": "1.5",
      "body.urgent": "true",
    };

    expect(readArguments(values, schemaFields(SCHEMA))).toEqual({
      arguments: { to: ["a@x.io", "b@x.io"], body: { amount: 1.5, urgent: true } },
      invalid: [],
    });
  });

  it("names the values it cannot read", () => {
    const values = { limit: "1.5", "body.amount": "many", "body.extra": "{" };

    expect(readArguments(values, schemaFields(SCHEMA)).invalid).toEqual([
      "limit",
      "body.amount",
      "body.extra",
    ]);
  });
});
