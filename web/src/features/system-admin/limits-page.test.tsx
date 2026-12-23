// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { LimitsPage } from "./limits-page";

const save = vi.hoisted(() => vi.fn<(variables: { body: unknown }, options?: unknown) => void>());

vi.mock("./system-queries", () => ({
  useSystemLimits: () => ({
    isError: false,
    data: { max_file_mb: 50, quotas: { agents: 5 }, rates: { max_active_runs: 2 } },
  }),
  useSaveSystemLimits: () => ({ mutate: save, isError: false, isPending: false }),
}));

afterEach(cleanup);

it("saves every group of limits at once and keeps the values that did not change", () => {
  render(
    <I18nProvider language="en">
      <ToastProvider>
        <LimitsPage />
      </ToastProvider>
    </I18nProvider>,
  );
  const agents = screen.getByLabelText("Agents");
  fireEvent.change(agents, { target: { value: "3" } });
  fireEvent.submit(agents.closest("form")!);

  expect(save.mock.calls[0]?.[0].body).toMatchObject({
    max_file_mb: 50,
    quotas: { agents: 3, documents: 0 },
    rates: { max_active_runs: 2, messages_per_api_key_per_minute: 0 },
  });
});
