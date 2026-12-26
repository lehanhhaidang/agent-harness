// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { listMcpAppsQueryKey, type McpAppResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { AddMcpAppDialog } from "./mcp-app-dialog";
import * as queries from "./tool-queries";

const push = vi.fn<(path: string) => void>();
vi.mock("next/navigation", () => ({ useRouter: () => ({ push }) }));

type Options = { onSuccess: (server: { id: string }) => void };
const add = vi.fn<(variables: unknown, options: Options) => void>((_, options) =>
  options.onSuccess({ id: "s1" }),
);
const signIn = vi.fn<(variables: unknown, options: unknown) => void>();
const idle = { reset: vi.fn<() => void>(), isError: false, isPending: false };

beforeEach(() => {
  vi.spyOn(queries, "useAddMcpServer").mockReturnValue({ ...idle, mutate: add } as never);
  vi.spyOn(queries, "useMcpSignIn").mockReturnValue({ ...idle, mutate: signIn } as never);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

const app: McpAppResponse = {
  id: "github",
  name: "GitHub",
  url: "https://github.example.com/mcp",
  auth: "headers",
  needs_client: false,
  scope: "",
  docs_url: "https://example.com/docs",
};
const drive: McpAppResponse = {
  ...app,
  id: "google_drive",
  name: "Google Drive",
  auth: "oauth",
  needs_client: true,
  scope: "files offline_access",
};
const CALLBACK = "https://dawkeep.example.com/callback";

function open(only: McpAppResponse, callback_url: string | null = CALLBACK) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(listMcpAppsQueryKey(), { callback_url, apps: [only] });
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <AddMcpAppDialog />
      </I18nextProvider>
    </QueryClientProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Add app" }));
}

function submit(values: Record<string, string>) {
  for (const [label, value] of Object.entries(values))
    fireEvent.change(screen.getByLabelText(label), { target: { value } });
  const form = screen.getByLabelText("Name").closest("form");
  if (form) fireEvent.submit(form);
}

it("sends a token as a bearer header and opens the tools to review", () => {
  open(app);
  submit({ Token: " example-token " });
  expect(add.mock.calls[0]?.[0]).toMatchObject({
    body: {
      name: "GitHub",
      url: app.url,
      auth: "headers",
      headers: { Authorization: "Bearer example-token" },
    },
  });
  expect(push).toHaveBeenCalledWith("/tools/mcp/s1");
  expect(signIn).not.toHaveBeenCalled();
});

it("shows the redirect address for the admin's own client, then goes on to the sign-in", () => {
  open(drive);
  expect(screen.getByText(CALLBACK)).toBeTruthy();
  submit({ "Client ID": "client-1", "Client secret": "example-secret" });
  expect(add.mock.calls[0]?.[0]).toMatchObject({
    body: {
      scope: drive.scope,
      headers: {},
      client_id: "client-1",
      client_secret: "example-secret",
    },
  });
  expect(signIn.mock.calls[0]?.[0]).toEqual({ path: { server_id: "s1" } });
});

it("does not add an app that cannot sign in yet", () => {
  open(drive, null);
  expect(screen.getByRole("alert").textContent).toContain("PUBLIC_URL");
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Add and sign in" }).disabled).toBe(
    true,
  );
});
