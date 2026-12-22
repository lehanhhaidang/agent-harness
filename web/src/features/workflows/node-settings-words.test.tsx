// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import { type GraphNode, type NodeKind, STARTER_SETTINGS } from "./graph";
import { NodeSettings } from "./node-settings";

afterEach(cleanup);

function Form({ kind, extra }: { kind: NodeKind; extra: Record<string, unknown> }) {
  const [settings, setSettings] = useState<Record<string, unknown>>({
    ...(STARTER_SETTINGS[kind] as Record<string, unknown>),
    ...extra,
  });
  const node: GraphNode = { key: "a", type: kind, title: "", position: { x: 0, y: 0 }, settings };
  return (
    <NodeSettings
      node={node}
      settings={settings}
      variables={[]}
      issueOf={(setting) => ({ setting, message: null })}
      onChange={setSettings}
    />
  );
}

/** Every text key a form asked for that no locale file has. */
function missingWords(kind: NodeKind, extra: Record<string, unknown> = {}) {
  const i18n = createI18n("en");
  const missing = new Set<string>();
  i18n.options.saveMissing = true;
  i18n.on("missingKey", (_languages, _namespace, key: string) => missing.add(key));
  render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { enabled: false } } })}
    >
      <I18nextProvider i18n={i18n}>
        <Form kind={kind} extra={extra} />
      </I18nextProvider>
    </QueryClientProvider>,
  );
  // Rows and optional blocks bring their own labels.
  for (const box of screen.queryAllByRole("checkbox")) fireEvent.click(box);
  for (const add of screen.queryAllByRole("button", { name: /^Add/ })) fireEvent.click(add);
  return [...missing];
}

const VARIANTS: [NodeKind, Record<string, unknown>][] = [
  ["merge", { join: "inner", duplicates: "all" }],
  ["data_table", { operation: "insert" }],
  ["data_table", { operation: "upsert" }],
  ["data_table", { operation: "delete" }],
  ["compression", { operation: "decompress" }],
  ["http_request", { method: "POST" }],
  ["wait", { until: "2030-01-01T00:00:00Z" }],
];

it.each([
  ...(Object.keys(STARTER_SETTINGS) as NodeKind[]).map((kind) => [kind, {}] as const),
  ...VARIANTS,
])("has words for every label in the %s form %o", (kind, extra) => {
  expect(missingWords(kind, extra)).toEqual([]);
});
