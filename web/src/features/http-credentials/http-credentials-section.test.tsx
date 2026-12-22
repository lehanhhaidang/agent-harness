// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { type HttpCredentialResponse, listHttpCredentialsQueryKey } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import * as queries from "./http-credential-queries";
import { HttpCredentialsSection } from "./http-credentials-section";

const save = vi.fn<(variables: unknown, options: unknown) => void>();
const mutation = { mutate: save, reset: vi.fn<() => void>(), isError: false, isPending: false };

beforeEach(() => {
  vi.spyOn(queries, "useCreateHttpCredential").mockReturnValue(mutation as never);
  vi.spyOn(queries, "useUpdateHttpCredential").mockReturnValue(mutation as never);
});
afterEach(() => {
  cleanup();
  save.mockReset();
  vi.restoreAllMocks();
});

const shop: HttpCredentialResponse = {
  id: "c1",
  name: "Shop API",
  kind: "header",
  allowed_hosts: ["api.shop.vn"],
  values: { name: "X-Key", value: "sk-****cdef" },
  used_by: [{ id: "w1", name: "Orders" }],
  created_at: "2026-12-23T00:00:00Z",
  updated_at: "2026-12-23T00:00:00Z",
};

function show(credentials: HttpCredentialResponse[]) {
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(listHttpCredentialsQueryKey(), credentials);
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
