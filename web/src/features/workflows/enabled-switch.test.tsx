// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { client as api, type WorkflowUseResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { EnabledSwitch } from "./enabled-switch";

const ID = "01a2a110-daf8-72d8-a60c-925fe2a7686f";
const AGENT: WorkflowUseResponse = {
  kind: "agent",
  id: "01a2a110-daf8-72d8-a60c-925fe2a76862",
  name: "Support",
};

afterEach(cleanup);

/** Clicks the switch of a workflow that is on; returns the methods the server saw. */
function turnOff(uses: WorkflowUseResponse[]) {
  const methods: string[] = [];
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) => {
      methods.push(request.method);
      const body = request.method === "GET" ? uses : { code: "workflow_not_found", message: "" };
      return Response.json(body, { status: request.method === "GET" ? 200 : 404 });
    }) as typeof fetch,
  });
  const queries = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queries}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <EnabledSwitch workflow={{ id: ID, name: "Refund", enabled: true }} />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("switch"));
  return methods;
}

it("names the agents that lose the workflow before it is turned off", async () => {
  const methods = turnOff([AGENT]);

  const link = await screen.findByRole("link", { name: "Support" });
  expect(link.getAttribute("href")).toBe(`/agents/${AGENT.id}/tools`);
  expect(methods).toEqual(["GET"]);
  fireEvent.click(screen.getByRole("button", { name: "Turn off" }));
  await waitFor(() => expect(methods).toEqual(["GET", "PUT"]));
});

it("turns a workflow that nothing calls off at once", async () => {
  const methods = turnOff([]);

  await waitFor(() => expect(methods).toEqual(["GET", "PUT"]));
  expect(screen.queryByRole("button", { name: "Turn off" })).toBeNull();
});
