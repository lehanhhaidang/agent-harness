// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { WorkflowResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { readClip } from "./clipboard";
import { TopBar, type TopBarProps } from "./top-bar";

vi.mock("next/navigation", () => ({
  usePathname: () => "/workflows/wf",
  useRouter: () => ({ push: vi.fn<() => void>() }),
}));
afterEach(cleanup);

const workflow = { id: "wf", name: "Orders", enabled: true } as WorkflowResponse;

function renderBar(props: Partial<TopBarProps> = {}) {
  const noop = vi.fn<() => void>();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <TopBar
            workflow={workflow}
            graph={{ nodes: [], edges: [] }}
            status="saved"
            revision="r1"
            retry={noop}
            problems={[]}
            checklistOpen={false}
            onChecklistOpen={noop}
            onAttempt={noop}
            onReported={noop}
            onSelect={noop}
            onRestored={noop}
            {...props}
          />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

it("links both tabs and keeps rare actions in the menu", async () => {
  renderBar();
  expect(screen.getByRole("link", { name: "Editor" }).getAttribute("aria-current")).toBe("page");
  expect(screen.getByRole("link", { name: "Runs" }).getAttribute("href")).toBe(
    "/workflows/wf/runs",
  );
  expect(screen.queryByText("Versions")).toBeNull();
  fireEvent.click(screen.getByRole("button", { name: "More actions" }));
  fireEvent.click(await screen.findByRole("menuitem", { name: /delete/i }));
  expect(await screen.findByRole("dialog")).toBeTruthy();
});

it("cannot publish an unsaved draft and offers to retry", () => {
  const retry = vi.fn<() => void>();
  renderBar({ status: "error", retry });
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Publish" }).disabled).toBe(true);
  fireEvent.click(screen.getByRole("button", { name: "Retry save" }));
  expect(retry).toHaveBeenCalledOnce();
});

it("copies a conflicting draft as steps the canvas can paste", () => {
  const writeText = vi.fn<(text: string) => Promise<void>>().mockResolvedValue();
  Object.defineProperty(navigator, "clipboard", { value: { writeText }, configurable: true });
  const node = { version: 1, title: "", position: { x: 0, y: 0 }, settings: {} };
  const graph = {
    nodes: [
      { ...node, key: "start", type: "start" as const },
      { ...node, key: "end", type: "end" as const },
    ],
    edges: [],
  };
  renderBar({ status: "conflict", graph });
  fireEvent.click(screen.getByRole("button", { name: "Copy draft" }));
  const catalog = [{ type: "end", version: 1 }] as WorkflowResponse["catalog"];
  expect(readClip(writeText.mock.lastCall![0], catalog)?.nodes.map((step) => step.key)).toEqual([
    "end",
  ]);
});
