// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { variablesFor } from "./graph";
import { NodeSettings } from "./node-settings";
import { WorkflowBots } from "./workflow-chat";

const { bots, connect, add } = vi.hoisted(() => ({
  add: vi.fn<(params: { body: Record<string, unknown> }) => Promise<unknown>>(),
  bots: vi.fn<() => Promise<unknown>>(),
  connect: vi.fn<(params: { body: Record<string, unknown> }) => Promise<unknown>>(),
}));
vi.mock("@/shared/api", async (importOriginal) => ({
  ...(await importOriginal<typeof import("@/shared/api")>()),
  listWorkflowBotsOptions: () => ({ queryKey: ["bots"], queryFn: bots }),
  listConnectionsOptions: () => ({
    queryKey: ["connections"],
    queryFn: () =>
      Promise.resolve([
        { id: "c1", name: "News", channel: "telegram", account: { username: "news_bot" } },
        { id: "c2", name: "Guild", channel: "discord", account: { username: "guild_bot" } },
      ]),
  }),
  connectWorkflowBotMutation: () => ({ mutationFn: connect }),
  addWorkflowChatMutation: () => ({ mutationFn: add }),
}));

beforeEach(() => {
  bots.mockResolvedValue([]);
  connect.mockResolvedValue({});
  add.mockResolvedValue({});
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function show(children: ReactNode) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>{children}</I18nextProvider>
    </QueryClientProvider>,
  );
}

function step(type: GraphNode["type"], settings: Record<string, unknown>): GraphNode {
  return { key: type, type, title: "", position: { x: 0, y: 0 }, settings };
}

function form(node: GraphNode) {
  const change = vi.fn<(settings: Record<string, unknown>) => void>();
  show(
    <NodeSettings
      node={node}
      settings={node.settings}
      variables={[]}
      issueOf={(setting) => ({ setting, message: null })}
      onChange={change}
    />,
  );
  return change;
}

async function pick(option: RegExp | string) {
  const item = await screen.findByRole("option", { name: option });
  // Base UI selects on click only after the press started on the item.
  fireEvent.pointerDown(item, { pointerType: "mouse" });
  fireEvent.mouseUp(item);
  fireEvent.click(item);
}

it("turns the chat trigger on, and asks for a queue length only when messages wait", () => {
  const change = form(step("start", {}));
  fireEvent.click(screen.getByRole("checkbox", { name: "From a chat message" }));
  expect(change.mock.lastCall?.[0]).toEqual({ chat: {} });
  cleanup();

  form(step("start", { chat: {} }));
  expect(screen.getByLabelText<HTMLInputElement>("Messages that may wait").value).toBe("5");
  cleanup();

  form(step("start", { chat: { on_busy: "skip" } }));
  expect(screen.queryByLabelText("Messages that may wait")).toBeNull();
});

it("asks a Reply step for no connection and no chat", () => {
  form(step("reply", { message: "Hi", format: "markdown" }));
  expect(screen.getByText("Message")).toBeTruthy();
  expect(screen.queryByText("Connection")).toBeNull();
  expect(screen.queryByText("Chat")).toBeNull();
});

it("connects a bot only after someone chose who may write", async () => {
  show(<WorkflowBots workflowId="w1" />);
  fireEvent.click(await screen.findByRole("button", { name: "Connect a bot" }));
  const save = screen.getByRole("button", { name: "Connect" });

  fireEvent.click(screen.getByRole("combobox", { name: "Bot" }));
  await screen.findByRole("option", { name: /guild_bot/ });
  await pick(/news_bot/);
  expect(save).toHaveProperty("disabled", true);

  fireEvent.click(screen.getByRole("combobox", { name: "Who can chat" }));
  await pick("Only people you allow");
  fireEvent.click(save);
  await waitFor(() => expect(connect).toHaveBeenCalled());
  expect(connect.mock.lastCall?.[0]).toMatchObject({
    path: { workflow_id: "w1" },
    body: { connection_id: "c1", access_mode: "allowlist" },
  });
});

it("offers what the message carries to later steps", () => {
  const start = step("start", { chat: {} });
  const graph = {
    version: 1 as const,
    nodes: [start, step("end", {})],
    edges: [{ source: "start", handle: "out", target: "end" }],
  };
  expect(variablesFor(graph, "end")).toContain("start.message.text");
  expect(variablesFor(graph, "end")).toContain("start.message.sender.id");
  start.settings = {};
  expect(variablesFor(graph, "end")).not.toContain("start.message.text");
});

it("asks how long to wait only when the Reply step waits", () => {
  const change = form(step("reply", { message: "Buy?" }));
  expect(screen.queryByLabelText("Minutes to wait")).toBeNull();
  fireEvent.click(screen.getByRole("checkbox", { name: "Wait for the person's answer" }));
  expect(change.mock.lastCall?.[0]).toEqual({ message: "Buy?", wait: true });
  cleanup();

  form(step("reply", { message: "Buy?", wait: true }));
  expect(screen.getByLabelText<HTMLInputElement>("Minutes to wait").value).toBe("60");
});

it("shows the one thing a button does, and drops the other when it changes", async () => {
  const settings = { message: "Buy?", buttons: [[{ text: "Yes", value: "yes" }]] };
  const change = form(step("reply", settings));
  expect(screen.getByText("Value")).toBeTruthy();
  expect(screen.queryByText("Address")).toBeNull();
  fireEvent.click(screen.getByRole("combobox", { name: "When pressed" }));
  await pick("Open an address");
  expect(change.mock.lastCall?.[0]).toMatchObject({ buttons: [[{ text: "Yes", url: "" }]] });
});

it("lists a widget with a link to its page, and adds an API", async () => {
  bots.mockResolvedValue([{ id: "d1", kind: "widget", name: "Shop", enabled: false }]);
  show(<WorkflowBots workflowId="w1" />);
  const link = await screen.findByRole("link", { name: /Shop/ });
  expect(link.getAttribute("href")).toBe("/workflows/w1/chats/d1");

  fireEvent.click(screen.getByRole("button", { name: "Add a widget or API" }));
  fireEvent.click(screen.getByRole("combobox", { name: "Kind" }));
  await pick("API");
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: "Server" } });
  fireEvent.click(screen.getByRole("button", { name: "Add" }));
  await waitFor(() => expect(add).toHaveBeenCalled());
  expect(add.mock.lastCall?.[0]).toMatchObject({
    path: { workflow_id: "w1" },
    body: { kind: "api", name: "Server" },
  });
});
