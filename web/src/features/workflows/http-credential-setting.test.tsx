// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { listHttpCredentialsQueryKey } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { NodeSettings } from "./node-settings";

afterEach(cleanup);

function show(credential_id: string | null, saved: { id: string; name: string }[]) {
  const settings = { method: "GET", url: "https://api.shop.vn", credential_id };
  const node: GraphNode = {
    key: "fetch",
    type: "http_request",
    title: "",
    position: { x: 0, y: 0 },
    settings,
  };
  const client = new QueryClient({ defaultOptions: { queries: { staleTime: Infinity } } });
  client.setQueryData(listHttpCredentialsQueryKey(), saved as never);
  const change = vi.fn<(settings: Record<string, unknown>) => void>();
  render(
    <QueryClientProvider client={client}>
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

async function choose(option: string) {
  fireEvent.click(screen.getByRole("combobox", { name: "Credential" }));
  const item = await screen.findByRole("option", { name: option });
  // Base UI selects on click only after the press started on the item.
  fireEvent.pointerDown(item, { pointerType: "mouse" });
  fireEvent.mouseUp(item);
  fireEvent.click(item);
}

it("keeps only the id of the chosen credential, and none as null", async () => {
  const saved = [{ id: "c1", name: "Shop API" }];
  const change = show(null, saved);
  await choose("Shop API");
  expect(change.mock.lastCall?.[0].credential_id).toBe("c1");
  cleanup();

  const imported = show("", saved);
  await choose("None");
  expect(imported.mock.lastCall?.[0].credential_id).toBeNull();
});

it("says where to add a credential when there is none", () => {
  show(null, []);
  const link = screen.getByRole("link", { name: "Connections" });
  expect(link.getAttribute("href")).toBe("/connections");
});

it("fills the request from a cURL command and asks for a credential instead of its token", () => {
  const change = show(null, []);
  fireEvent.click(screen.getByRole("button", { name: "Import cURL" }));
  const command = screen.getByLabelText("Command");
  fireEvent.change(command, { target: { value: "wget https://a.example" } });
  fireEvent.submit(command.closest("form")!);
  expect(change).not.toHaveBeenCalled();
  expect(screen.getByText(/not a complete cURL command/)).toBeTruthy();

  const text = `curl -H 'Authorization: Bearer sk-1' https://a.example -L -d '{"a":1}'`;
  fireEvent.change(command, { target: { value: text } });
  fireEvent.submit(command.closest("form")!);

  expect(change.mock.lastCall?.[0]).toMatchObject({
    method: "POST",
    url: "https://a.example",
    body: { a: 1 },
    credential_id: "",
  });
  expect(screen.getByText(/must not hold secrets: Authorization/)).toBeTruthy();
  expect(screen.getByText("Not carried over: -L")).toBeTruthy();
});
