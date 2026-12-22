// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { type RunFilter, RunFilters } from "./run-filters";

afterEach(cleanup);

it("changes one filter at a time and keeps a chosen error that is no longer on screen", () => {
  const onChange = vi.fn<(value: RunFilter) => void>();
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <RunFilters
        value={{ trigger: "schedule", error_code: "still_running" }}
        errors={["http_status"]}
        onChange={onChange}
      />
    </I18nextProvider>,
  );
  const error = screen.getByRole("combobox", { name: "Error" });
  expect((error as HTMLSelectElement).value).toBe("still_running");
  expect(error.querySelectorAll("option")).toHaveLength(3);

  fireEvent.change(screen.getByRole("combobox", { name: "Status" }), {
    target: { value: "skipped" },
  });
  expect(onChange).toHaveBeenLastCalledWith({
    trigger: "schedule",
    error_code: "still_running",
    status: "skipped",
  });
  fireEvent.change(screen.getByRole("combobox", { name: "Trigger" }), { target: { value: "" } });
  expect(onChange.mock.lastCall?.[0].trigger).toBeUndefined();
});
