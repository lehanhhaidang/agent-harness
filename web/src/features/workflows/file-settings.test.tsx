// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { getWorkflowFileQueryKey } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { NodeSettings } from "./node-settings";

afterEach(cleanup);

function show(
  type: GraphNode["type"],
  initial: Record<string, unknown>,
  prepare?: (client: QueryClient) => void,
) {
  const saved: Record<string, unknown>[] = [];
  function Harness() {
    const [settings, setSettings] = useState(initial);
    const node: GraphNode = { key: "make", type, title: "", position: { x: 0, y: 0 }, settings };
    return (
      <NodeSettings
        node={node}
        settings={settings}
        variables={["report.json"]}
        issueOf={(setting) => ({ setting, message: null })}
        onChange={(next) => {
          saved.push(next);
          setSettings(next);
        }}
      />
    );
  }
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, enabled: false } },
  });
  prepare?.(client);
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <Harness />
      </I18nextProvider>
    </QueryClientProvider>,
  );
  return saved;
}

async function choose(field: string, option: string) {
  const select = screen.getByRole("combobox", { name: field });
  fireEvent.click(select);
  const item = await screen.findByRole("option", { name: option });
  // Base UI selects on click only after the press started on the item.
  fireEvent.pointerDown(item, { pointerType: "mouse" });
  fireEvent.mouseUp(item);
  fireEvent.click(item);
}

const rows = { node_key: "fetch", port: "out", path: ["items"] };

it("asks for text instead of an input node once the file is Markdown", async () => {
  const saved = show("convert_to_file", { source: rows, format: "csv", filename: "jobs.csv" });
  expect(screen.queryByText("Text")).toBeNull();

  await choose("File format", "Markdown");

  expect(saved.at(-1)).toMatchObject({ format: "md", filename: "jobs.md" });
  expect(saved.at(-1)?.source).toBeUndefined();
  expect(screen.getByText("Text")).toBeTruthy();
  expect(screen.queryByText("Input node")).toBeNull();
});

it("needs an input node again after leaving Markdown", async () => {
  const saved = show("convert_to_file", { text: "# Hi", format: "md", filename: "jobs.md" });

  await choose("File format", "JSON");

  expect(saved.at(-1)).toMatchObject({ format: "json", filename: "jobs.json" });
  expect(saved.at(-1)?.source).toBeDefined();
  expect(saved.at(-1)?.text).toBeUndefined();
});

it("offers an attached file on the Send step", () => {
  show("send", { connection_id: "", chat: "", message: "" });

  expect(screen.getByText("Attached file (optional)")).toBeTruthy();
  expect(screen.getByText(/{{make_file\.items}}/)).toBeTruthy();
});

it("names an uploaded file instead of showing its id", () => {
  const id = "01a29e76-b13f-7090-a02d-a40c4038fa5e";
  show("extract_from_file", { file_id: id }, (client) =>
    client.setQueryData(getWorkflowFileQueryKey({ path: { file_id: id } }), {
      file_id: id,
      name: "profile.md",
      mime: "text/markdown",
      size: 4,
      expires_at: "2027-01-21T00:00:00Z",
    }),
  );

  expect(screen.getByRole("button", { name: "Download · profile.md" })).toBeTruthy();
  expect(screen.getByRole("button", { name: "Replace file" })).toBeTruthy();
  expect(screen.getByText(/Kept while/)).toBeTruthy();
  expect(screen.queryByText(new RegExp(id))).toBeNull();
});

it("asks which message to change, and not for files, once a send step edits", async () => {
  const saved = show("send", { connection_id: "", chat: "", message: "" });
  expect(screen.queryByText("Message id")).toBeNull();

  await choose("Action", "Change a message sent before");

  expect(saved.at(-1)).toMatchObject({ operation: "edit" });
  expect(screen.getByText("Message id")).toBeTruthy();
  expect(screen.queryByText("Attached file (optional)")).toBeNull();
});

it("adds a link button", () => {
  const saved = show("send", { connection_id: "", chat: "", message: "" });

  fireEvent.click(screen.getByRole("button", { name: "Add button" }));

  expect(saved.at(-1)).toMatchObject({ buttons: [[{ text: "", url: "" }]] });
});
