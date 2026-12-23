import { expect, it } from "vitest";

import type { PropertyConditionBody, PropertyFieldBody } from "@/shared/api";

import {
  newDraft,
  readPropertyValue,
  sameFilters,
  toConditions,
  toDrafts,
} from "./property-values";

const FIELDS: PropertyFieldBody[] = [
  { name: "status", type: "text" },
  { name: "price", type: "number" },
  { name: "effective_to", type: "date" },
];

it("keeps saved conditions as they are when nothing is edited", () => {
  const conditions: PropertyConditionBody[] = [
    { field: "status", operator: "in", value: ["a, b", "c"], or_empty: false },
    { field: "price", operator: "gte", value: 10.5, or_empty: true },
    { field: "effective_to", operator: "gte", value: "today", or_empty: true },
    { field: "status", operator: "empty", value: null, or_empty: false },
  ];

  expect(toConditions(toDrafts(conditions), FIELDS)).toEqual(conditions);
});

it("drops the value and the empty choice of a condition that takes none", () => {
  const draft = { ...newDraft(FIELDS[0]!), text: "x", operator: "empty" as const, orEmpty: true };

  expect(toConditions([draft], FIELDS)).toEqual([
    { field: "status", operator: "empty", value: null, or_empty: false },
  ]);
});

it("reads a blank value as none and a number as a number", () => {
  expect(readPropertyValue("  ", "text")).toBeNull();
  expect(readPropertyValue("0", "number")).toBe(0);
  expect(readPropertyValue(" HR ", "text")).toBe("HR");
});

it("compares filters by base, ignoring order and bases without conditions", () => {
  const a = { knowledge_base_id: "a", conditions: [{ field: "s", operator: "empty" as const }] };
  const b = { knowledge_base_id: "b", conditions: [{ field: "t", operator: "empty" as const }] };

  expect(sameFilters([a, b], [b, a, { knowledge_base_id: "c", conditions: [] }])).toBe(true);
  expect(sameFilters([a], undefined)).toBe(false);
  expect(
    sameFilters([a], [{ ...a, conditions: [{ field: "s", operator: "not_empty" as const }] }]),
  ).toBe(false);
});
