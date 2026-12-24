// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import {
  getHttpSignInQueryKey,
  type HttpCredentialResponse,
  listHttpCredentialsQueryKey,
} from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import * as queries from "./http-credential-queries";
import { HttpCredentialsSection } from "./http-credentials-section";

const search = vi.hoisted(() => ({ value: "" }));
vi.mock("next/navigation", () => ({ useSearchParams: () => new URLSearchParams(search.value) }));

const save = vi.fn<(variables: unknown, options: unknown) => void>();
const mutation = { mutate: save, reset: vi.fn<() => void>(), isError: false, isPending: false };

beforeEach(() => {
  vi.spyOn(queries, "useCreateHttpCredential").mockReturnValue(mutation as never);
  vi.spyOn(queries, "useUpdateHttpCredential").mockReturnValue(mutation as never);
});
afterEach(() => {
  cleanup();
  save.mockReset();
  search.value = "";
  vi.restoreAllMocks();
});

const shop: HttpCredentialResponse = {
  id: "c1",
  name: "Shop API",
  kind: "header",
  allowed_hosts: ["api.shop.vn"],
  values: { name: "X-Key", value: "sk-****cdef" },
  used_by: [{ id: "w1", name: "Orders" }],
  signed_in: null,
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
};

function show(credentials: HttpCredentialResponse[]) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(listHttpCredentialsQueryKey(), credentials);
  client.setQueryData(getHttpSignInQueryKey(), { callback_url: "https://h.test/callback" });
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <HttpCredentialsSection />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

const type = (label: string, value: string) =>
  fireEvent.change(screen.getByLabelText(label), { target: { value } });

it("saves a new credential with its hosts, one per line", () => {
  show([]);
  fireEvent.click(screen.getByRole("button", { name: "Add credential" }));
  type("Name", " Shop API ");
  type("Token", "sk-1");
  type("Allowed hosts", "api.shop.vn\n*.shop.com, ");
  const form = screen.getByLabelText("Token").closest("form");
  if (form) fireEvent.submit(form);

  expect(save.mock.calls[0]?.[0]).toEqual({
    body: {
      name: "Shop API",
      kind: "bearer",
      allowed_hosts: ["api.shop.vn", "*.shop.com"],
      values: { token: "sk-1" },
    },
  });
});

it("shows where a credential is used, blocks deleting it, and sends a masked secret back unchanged", () => {
  show([shop]);
  expect(screen.getByText("Used by Orders")).toBeTruthy();
  expect(screen.getByRole<HTMLButtonElement>("button", { name: "Delete" }).disabled).toBe(true);

  fireEvent.click(screen.getByRole("button", { name: "Edit" }));
  type("Name", "Shop");
  const form = screen.getByLabelText("Value").closest("form");
  if (form) fireEvent.submit(form);

  expect(save.mock.calls[0]?.[0]).toEqual({
    path: { credential_id: "c1" },
    body: { name: "Shop", allowed_hosts: ["api.shop.vn"], values: shop.values },
  });
});

it("edits several headers: one kept by its mask, one removed, one added", () => {
  const values = { "X-App": "app-****89", "X-Key": "sk-****cdef" };
  show([{ ...shop, kind: "headers", values }]);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));

  fireEvent.click(screen.getAllByRole("button", { name: "Remove" })[0]!);
  fireEvent.click(screen.getByRole("button", { name: "Add header" }));
  fireEvent.change(screen.getAllByLabelText("Header name")[1]!, { target: { value: " X-New " } });
  fireEvent.change(screen.getAllByLabelText("Value")[1]!, { target: { value: "new" } });
  fireEvent.submit(screen.getAllByLabelText("Value")[0]!.closest("form")!);

  expect(save.mock.calls[0]?.[0]).toMatchObject({
    body: { values: { "X-Key": "sk-****cdef", "X-New": "new" } },
  });
});

it("shows where client credentials get their token, and leaves the scope optional", () => {
  const values = {
    token_url: "https://id.shop.vn/token",
    client_id: "app",
    client_secret: "sk-****cdef",
    client_auth: "body",
  };
  show([{ ...shop, kind: "oauth2_client", values }]);
  fireEvent.click(screen.getByRole("button", { name: "Edit" }));

  expect(screen.getByLabelText<HTMLInputElement>("Token address").value).toBe(values.token_url);
  expect(screen.getByLabelText<HTMLInputElement>("Scope (optional)").required).toBe(false);
  fireEvent.submit(screen.getByLabelText("Client id").closest("form")!);

  expect(save.mock.calls[0]?.[0]).toMatchObject({ body: { values: { ...values, scope: "" } } });
});

it("fills in what a known service needs, and says how a sign-in ended", async () => {
  search.value = "http_signed_in=1";
  show([{ ...shop, kind: "oauth2_user", signed_in: false, used_by: [] }]);
  expect(screen.getByText(/^Signed in\. Workflows/)).toBeTruthy();
  expect(screen.getByText(/Not signed in yet/)).toBeTruthy();
  expect(screen.getByRole("button", { name: "Sign in" })).toBeTruthy();

  fireEvent.click(screen.getByRole("button", { name: "Add credential" }));
  fireEvent.click(screen.getByRole("combobox", { name: "Sent as" }));
  const option = await screen.findByRole("option", { name: "Sign in with an account (OAuth2)" });
  fireEvent.pointerDown(option, { pointerType: "mouse" });
  fireEvent.mouseUp(option);
  fireEvent.click(option);

  expect(screen.getByText("https://h.test/callback")).toBeTruthy();
  type("Name", "Google");
  type("Client id", "app");
  type("Client secret", "s");
  fireEvent.submit(screen.getByLabelText("Client id").closest("form")!);
  expect(save.mock.calls[0]?.[0]).toMatchObject({
    body: {
      kind: "oauth2_user",
      allowed_hosts: ["sheets.googleapis.com", "gmail.googleapis.com", "www.googleapis.com"],
      values: { client_auth: "body", token_url: "https://oauth2.googleapis.com/token" },
    },
  });
});
