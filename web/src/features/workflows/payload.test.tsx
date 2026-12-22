// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { Payload } from "./payload";
import { parsePath } from "./paths";

const writeText = vi.fn<(text: string) => Promise<void>>();
beforeEach(() => {
  writeText.mockReset().mockResolvedValue();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
});
afterEach(cleanup);

const show = () =>
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <Payload value={{ items: [{ title: "AI Engineer", "a.b": 1 }] }} source="fetch" port="out" />
    </I18nextProvider>,
  );

it("copies a path the path settings read back", async () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "Copy field path fetch.items[0].title" }));
  expect(await screen.findByText("Copied")).toBeTruthy();
  expect(writeText).toHaveBeenLastCalledWith("fetch.items.0.title");

  fireEvent.click(screen.getByRole("button", { name: /^Copy field path .*a\.b/ }));
  expect(parsePath(writeText.mock.lastCall![0])).toEqual(["fetch", "items", 0, "a.b"]);
});

it("copies an expression for a field inside a list, and none a variable cannot name", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "Copy expression fetch.items[0].title" }));
  expect(writeText).toHaveBeenLastCalledWith("{{fetch.items.0.title}}");
  expect(screen.queryByRole("button", { name: /^Copy expression .*a\.b/ })).toBeNull();
});

it("copies the item on the JSON view", () => {
  show();
  fireEvent.click(screen.getByRole("button", { name: "JSON" }));
  fireEvent.click(screen.getByRole("button", { name: "Copy" }));
  expect(JSON.parse(writeText.mock.lastCall![0])).toEqual({ title: "AI Engineer", "a.b": 1 });
});

it("says so when the browser refuses", async () => {
  writeText.mockRejectedValue(new Error("denied"));
  show();
  fireEvent.click(screen.getByRole("button", { name: "Copy field path fetch.items[0].title" }));
  expect(await screen.findByText("Could not copy")).toBeTruthy();
});
