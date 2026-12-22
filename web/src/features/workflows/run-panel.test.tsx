// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";
import { createI18n } from "@/shared/i18n";
import { RunDialog } from "./run-panel";

const { plan, start } = vi.hoisted(() => ({
  plan: vi.fn<(params: unknown) => Promise<unknown>>(),
  start: vi.fn<(params: unknown) => Promise<unknown>>(),
}));
vi.mock("@/shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api")>()),
  planWorkflowTestMutation: () => ({ mutationFn: plan }),
  runWorkflowTestMutation: () => ({ mutationFn: start }),
}));
afterEach(cleanup);
it("blocks unsaved drafts and confirms a preview once even on repeated submit", async () => {
  plan.mockResolvedValue({ plan_id: "plan1", execute: [], reuse: [], costly: [], actions: [] });
  start.mockResolvedValue({ run_id: "run1" });
  const started = vi.fn<(id: string) => void>();
  const client = new QueryClient();
  const ui = (disabled: boolean) => (
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <RunDialog
          workflowId="wf"
          graph={{ nodes: [], edges: [] }}
          disabled={disabled}
          revision="r2"
          onStarted={started}
        >
          Run
        </RunDialog>
      </I18nextProvider>
    </QueryClientProvider>
  );
  const view = render(ui(true));
  const run = () => screen.getByRole("button", { name: "Run" });
  fireEvent.click(run());
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(plan).not.toHaveBeenCalled();
  view.rerender(ui(false));
  fireEvent.click(run());
  fireEvent.click(await screen.findByRole("button", { name: "Preview run" }));
  const confirm = await screen.findByRole("button", { name: "Confirm run" });
  const form = confirm.closest("form")!;
  fireEvent.submit(form);
  fireEvent.submit(form);
  await waitFor(() => expect(started).toHaveBeenCalledWith("run1"));
  expect(start).toHaveBeenCalledTimes(1);
  expect(start.mock.calls[0]![0]).toMatchObject({
    body: {
      expected_draft_updated_at: "r2",
      plan_id: "plan1",
      confirm_actions: true,
      request_id: expect.any(String),
    },
  });
});
