import { expect, it } from "vitest";

import { buttonList, buttonRows } from "./send-buttons";

const a = { text: "A", url: "https://a.example" };
const b = { text: "B", url: "https://b.example" };
const c = { text: "C", url: "https://c.example" };

it("shows rows of buttons as one list and back", () => {
  const list = buttonList([[a, b], [c]]);
  expect(list.map((item) => [item.text, item.sameRow])).toEqual([
    ["A", false],
    ["B", true],
    ["C", false],
  ]);
  expect(buttonRows(list)).toEqual([[a, b], [c]]);
});

it("starts a row with the first button left after one is removed", () => {
  expect(buttonRows(buttonList([[a, b], [c]]).slice(1))).toEqual([[b], [c]]);
});

it("reads anything else as no buttons", () => {
  expect(buttonList(undefined)).toEqual([]);
  expect(buttonList("x")).toEqual([]);
});
