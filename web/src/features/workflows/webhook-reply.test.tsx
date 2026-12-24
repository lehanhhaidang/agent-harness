// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { NodeSettings } from "./node-settings";

afterEach(cleanup);

function show(type: GraphNode["type"], settings: Record<string, unknown>) {
  const node: GraphNode = { key: "step", type, title: "", position: { x: 0, y: 0 }, settings };
  const change = vi.fn<(settings: Record<string, unknown>) => void>();
  render(
    <QueryClientProvider client={new QueryClient()}>
      <I18nextProvider i18n={createI18n("en")}>
        <NodeSettings
          node={node}
          settings={settings}
          variables={[]}
          issueOf={(setting) => ({ setting, message: null })}
          onChange={change}
        />
      </I18nextProvider>
    </QueryClientProvider>,
  );
  return change;
}

const WAIT = "Wait for the workflow's answer";

it("offers waiting only for a webhook, and forgets the time when it is turned off", () => {
  show("start", {});
  expect(screen.queryByRole("checkbox", { name: WAIT })).toBeNull();
  cleanup();

  const on = show("start", { webhook: true });
  fireEvent.click(screen.getByRole("checkbox", { name: WAIT }));
  expect(on.mock.lastCall?.[0]).toEqual({ webhook: true, response: "wait" });
  cleanup();

  const off = show("start", { webhook: true, response: "wait", response_seconds: 60 });
  fireEvent.click(screen.getByRole("checkbox", { name: WAIT }));
  expect(off.mock.lastCall?.[0]).toEqual({ webhook: true });
});

it("shows the body that fits the kind of answer", () => {
  show("respond_to_webhook", { status: 200, headers: {}, respond_with: "json", body: { a: 1 } });
  expect(screen.getByLabelText("Body (JSON)")).toBeTruthy();
  cleanup();
  show("respond_to_webhook", { respond_with: "empty" });
  expect(screen.queryByLabelText("Body (JSON)")).toBeNull();
  expect(screen.getByLabelText<HTMLInputElement>("Status code").value).toBe("200");
});
