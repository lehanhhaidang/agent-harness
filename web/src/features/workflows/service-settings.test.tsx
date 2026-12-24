// @vitest-environment jsdom
import { readFileSync } from "node:fs";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { ServiceResponse } from "@/shared/api";
import { createI18n, supportedLanguages } from "@/shared/i18n";

import type { GraphNode, NodeKind } from "./graph";
import { NodeSettings } from "./node-settings";
import { serviceDefaults } from "./service-config";

const choices = vi.hoisted(() => vi.fn<(options: unknown) => Promise<unknown>>());
vi.mock("@/shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api")>()),
  listServiceChoicesOptions: (options: unknown) => ({
    queryKey: ["choices", options],
    queryFn: () => choices(options),
  }),
}));

const { services } = JSON.parse(
  readFileSync("../api/tests/fixtures/workflow_checks.json", "utf8"),
) as { services: Record<string, ServiceResponse> };

afterEach(cleanup);

function Form({ kind, start }: { kind: string; start: Record<string, unknown> }) {
  const [settings, setSettings] = useState(start);
  const node = {
    key: "a",
    type: kind as NodeKind,
    title: "",
    position: { x: 0, y: 0 },
    settings,
    definition: { service: services[kind] },
  } as GraphNode;
  return (
    <>
      <NodeSettings
        node={node}
        settings={settings}
        variables={[]}
        issueOf={(setting) => ({ setting, message: null })}
        onChange={setSettings}
      />
      <output>{JSON.stringify(settings)}</output>
    </>
  );
}

function show(kind: string, start: Record<string, unknown>) {
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <I18nextProvider i18n={createI18n("en")}>
        <Form kind={kind} start={start} />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}
const saved = () => JSON.parse(screen.getByRole("status").textContent ?? "{}");

async function pick(field: string, option: string) {
  fireEvent.click(screen.getByRole("combobox", { name: field }));
  const item = await screen.findByRole("option", { name: option });
  fireEvent.pointerDown(item, { pointerType: "mouse" });
  fireEvent.mouseUp(item);
  fireEvent.click(item);
}

it("shows the fields of the chosen operation and keeps only those", async () => {
  show("coingecko", { operation: "price", coin_ids: "bitcoin", currencies: "usd" });
  expect(screen.getByText("Coins")).toBeTruthy();
  await pick("Operation", "Get price history");
  expect(saved()).toEqual({ operation: "market_chart" });
  expect(screen.getByText("Coin")).toBeTruthy();
});

it("shows a field only when the one it depends on asks for it", async () => {
  show("quickchart", { operation: "chart", type: "bar" });
  expect(screen.queryByText("Label column")).toBeNull();
  await pick("Data from", "Columns of the rows");
  expect(screen.getByText("Label column")).toBeTruthy();
  expect(screen.queryByText("Data")).toBeNull();
});

it("adds a value the service offers to a list", async () => {
  choices.mockResolvedValue([{ value: "ethereum", label: "Ethereum (ETH)" }]);
  show("coingecko", { operation: "price", coin_ids: "bitcoin", currencies: "usd" });
  fireEvent.click(screen.getAllByRole("button", { name: "Pick from the service" })[0]!);
  fireEvent.click(await screen.findByRole("button", { name: "Ethereum (ETH)" }));
  expect(saved().coin_ids).toBe("bitcoin, ethereum");
});

it("edits rows of a form, and asks for choices with what they depend on", async () => {
  choices.mockResolvedValue([{ value: "Price", label: "Price (number)" }]);
  show("notion", {
    operation: "rows",
    credential_id: "c1",
    data_source_id: "d1",
    filter_by: "conditions",
  });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  const property = screen.getByText("Property").closest("[role=group]")!.parentElement!;
  fireEvent.click(within(property).getByRole("button", { name: "Pick from the service" }));
  fireEvent.click(await screen.findByRole("button", { name: "Price (number)" }));
  await pick("Condition", "Greater than");
  expect(saved().conditions).toEqual([{ property: "Price", condition: "greater_than" }]);
  expect(choices.mock.lastCall?.[0]).toMatchObject({
    path: { service: "notion", lookup: "properties" },
    query: { by: ["d1"], credential_id: "c1" },
  });
});

it("starts every service step with an operation it has", () => {
  expect(Object.keys(serviceDefaults).toSorted()).toEqual(Object.keys(services).toSorted());
  for (const [kind, { operation }] of Object.entries(serviceDefaults))
    expect(services[kind]?.operations.map(({ name }) => name)).toContain(operation);
});

it.each(supportedLanguages)("has words for everything a service shows (%s)", (language) => {
  const i18n = createI18n(language);
  const missing: string[] = [];
  const need = (key: string) => i18n.exists(key) || missing.push(key);
  for (const [kind, service] of Object.entries(services)) {
    need(`workflows.nodes.${kind}`);
    need(`workflows.canvas.about.${kind}`);
    if (service.hosts.length) need(`workflows.services.credentials.${kind}`);
    for (const { name, fields } of service.operations) {
      if (service.operations.length > 1) need(`workflows.services.operations.${kind}.${name}`);
      for (const field of fields.flatMap((given) => [given, ...given.columns]))
        need(`workflows.services.fields.${field.name}`);
    }
  }
  expect([...new Set(missing)]).toEqual([]);
});
