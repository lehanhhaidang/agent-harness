// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { AppDeletionResponse, AppResponse } from "@/shared/api";
import { client as api } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { DeleteAppPanel } from "./delete-app";

const replace = vi.fn<(href: string) => void>();
vi.mock("next/navigation", () => ({ useRouter: () => ({ replace }) }));

const app: AppResponse = {
  id: "01a2a110-daf8-72d8-a60c-925fe2a7686f",
  name: "Support",
  model: { provider: null, model: null },
  show_tool_activity: true,
  memory_tokens: 32_000,
  summarize_history: true,
  created_at: "2026-12-23T00:00:00Z",
};
const free: AppDeletionResponse = {
  used_by: [],
  channels: [
    {
      id: "01a2a110-daf8-72d8-a60c-925fe2a76861",
      kind: "widget",
      channel: null,
      name: "Shop widget",
      enabled: true,
    },
  ],
  conversation_count: 2,
};
const used: AppDeletionResponse = {
  ...free,
  used_by: [{ kind: "workflow", id: "01a2a110-daf8-72d8-a60c-925fe2a76862", name: "Daily report" }],
};

const json = (body: unknown, status = 200) =>
  new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });

/** Opens the dialog against a server that answers with `previews` in turn, and with `removal` to the delete. */
function open(
  previews: AppDeletionResponse[],
  removal = () => new Response(null, { status: 204 }),
) {
  const methods: string[] = [];
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) => {
      methods.push(request.method);
      if (request.method === "DELETE") return removal();
      return json(previews.length > 1 ? previews.shift() : previews[0]);
    }) as typeof fetch,
  });
  const queries = new QueryClient({
    defaultOptions: { queries: { retry: false }, mutations: { retry: false } },
  });
  render(
    <QueryClientProvider client={queries}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <DeleteAppPanel app={app} />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Delete" }));
  return methods;
}

async function typeName(name: string) {
  fireEvent.change(await screen.findByLabelText('Type "Support" to confirm'), {
    target: { value: name },
  });
  return screen.getByRole<HTMLButtonElement>("button", { name: "Delete" });
}

afterEach(() => {
  cleanup();
  replace.mockReset();
});

it("says what is lost and deletes only once the name is typed", async () => {
  const methods = open([free]);

  expect((await typeName("support")).disabled).toBe(true);
  expect(screen.getByText("Shop widget")).toBeTruthy();
  expect(screen.getByText("2 conversations will be deleted.")).toBeTruthy();
  fireEvent.click(await typeName("Support"));

  await waitFor(() => expect(replace).toHaveBeenCalledWith("/agents"));
  expect(methods.filter((method) => method === "DELETE")).toHaveLength(1);
});

it("links to what uses the agent and offers no delete", async () => {
  open([used]);

  const link = await screen.findByRole("link", { name: "Daily report" });
  expect(link.getAttribute("href")).toBe(`/workflows/${used.used_by[0]?.id}`);
  expect(screen.queryByRole("textbox")).toBeNull();
  expect(screen.getAllByRole("button").map((button) => button.textContent)).not.toContain("Delete");
});

it("shows what started using the agent while the dialog was open", async () => {
  open([free, used], () => json({ code: "app_in_use", message: "In use." }, 409));

  fireEvent.click(await typeName("Support"));

  expect(await screen.findByRole("link", { name: "Daily report" })).toBeTruthy();
  expect(replace).not.toHaveBeenCalled();
});
