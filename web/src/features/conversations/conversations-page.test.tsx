// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type {
  ConversationDetailResponse,
  ConversationRowResponse,
  LoggedMessageResponse,
} from "@/shared/api";
import { client as api } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { ConversationsPage } from "./conversations-page";

let query = "";
vi.mock("next/navigation", () => ({
  useRouter: () => ({ push: () => {} }),
  useSearchParams: () => new URLSearchParams(query),
}));

const APP = "01a2a110-daf8-72d8-a60c-925fe2a7686f";
const id = (at: number) => `01a2a110-daf8-72d8-a60c-${String(at).padStart(12, "0")}`;

const row = (
  at: number,
  change: Partial<ConversationRowResponse> = {},
): ConversationRowResponse => ({
  id: id(at),
  title: `Question ${at}`,
  created_at: "2026-12-20T12:00:00Z",
  updated_at: "2026-12-20T12:00:00Z",
  deployment: { id: id(900), name: "Shop widget", kind: "widget" },
  user: { subject: "visitor-abc123", name: null, is_anonymous: true },
  message_count: 1,
  failed_count: 0,
  ...change,
});

const answered: LoggedMessageResponse = {
  run_id: id(800),
  query: "Where is A-7?",
  answer: "It is on its way.",
  status: "succeeded",
  error_code: null,
  created_at: "2026-12-20T12:00:00Z",
  sources: [],
  tool_calls: [
    {
      tool: "find_order",
      label: null,
      status: "succeeded",
      error_code: null,
      arguments: { order: "A-7" },
      result: "Shipped on Monday",
      latency_ms: 40,
      position: 0,
    },
  ],
  questions: [],
  attachments: ["bill.pdf"],
  model_provider: "openai",
  model_name: "gpt-test",
  prompt_version: 1,
  input_tokens: 1200,
  output_tokens: 30,
  latency_ms: 1500,
};

let asked: URL[] = [];
const last = () =>
  asked.filter((url) => url.pathname.endsWith("/conversations")).at(-1)?.searchParams;

/** Renders the page against a server whose list answers with `pages` by their `before`. */
function open(
  list: (before: string | null) => ConversationRowResponse[],
  detail?: ConversationDetailResponse,
) {
  api.setConfig({
    baseUrl: "http://test.local",
    fetch: (async (request: Request) => {
      const url = new URL(request.url);
      asked.push(url);
      const body = url.pathname.endsWith("/deployments")
        ? []
        : url.pathname.endsWith("/conversations")
          ? list(url.searchParams.get("before"))
          : detail;
      return new Response(JSON.stringify(body), {
        headers: { "Content-Type": "application/json" },
      });
    }) as typeof fetch,
  });
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  render(
    <QueryClientProvider client={queries}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToastProvider>
          <ConversationsPage appId={APP} />
        </ToastProvider>
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

beforeEach(() => {
  query = "";
  asked = [];
  Element.prototype.scrollIntoView = () => {}; // jsdom has none
});
afterEach(cleanup);

it("lists who asked where, and marks failed answers", async () => {
  open(() => [row(1, { failed_count: 2 })]);

  const link = await screen.findByRole("link", { name: /Question 1/ });
  expect(link.getAttribute("href")).toBe(`/agents/${APP}/conversations?conversation=${id(1)}`);
  expect(link.textContent).toContain("Visitor abc123 · Shop widget");
  expect(link.textContent).toContain("2 failed");
});

it("says so when there is nothing, with and without a filter", async () => {
  open(() => []);

  await screen.findByText("Nobody has talked to this agent yet.");
  fireEvent.click(screen.getByRole("checkbox", { name: "Only with failed answers" }));

  await screen.findByText("No conversation matches.");
  expect(last()?.get("failed")).toBe("true");
});

it("searches when Enter is pressed", async () => {
  open(() => [row(1)]);
  const search = await screen.findByRole("searchbox", { name: "Search" });

  fireEvent.change(search, { target: { value: " refund " } });
  fireEvent.keyDown(search, { key: "Enter" });

  await waitFor(() => expect(last()?.get("search")).toBe("refund"));
});

it("loads older conversations and shows one that moved only once", async () => {
  const first = Array.from({ length: 50 }, (_, at) => row(at));
  open((before) => (before ? [row(49), row(50)] : first));

  fireEvent.click(await screen.findByRole("button", { name: "Show older" }));

  await screen.findByRole("link", { name: /Question 50/ });
  expect(last()?.get("before")).toBe(id(49));
  expect(screen.getAllByRole("link", { name: /Question \d+/ })).toHaveLength(51);
  expect(screen.queryByRole("button", { name: "Show older" })).toBeNull();
});

it("opens a conversation with its tool data, model, and errors", async () => {
  query = `conversation=${id(1)}`;
  const failed: LoggedMessageResponse = {
    ...answered,
    run_id: id(801),
    query: "And B-2?",
    answer: "",
    status: "failed",
    error_code: "model_unavailable",
    tool_calls: [],
    attachments: [],
  };
  open(() => [row(1)], { conversation: row(1), messages: [answered, failed] });

  const detail = within(await screen.findByRole("region", { name: "Conversation" }));
  await detail.findByText("It is on its way.");
  expect(detail.getByText("Shipped on Monday")).toBeTruthy();
  expect(detail.getByText("A-7")).toBeTruthy();
  expect(detail.getByText("bill.pdf")).toBeTruthy();
  expect(detail.getAllByText("1,200 tokens in, 30 out")).toHaveLength(2);
  expect(detail.getAllByText("1.5 s")).toHaveLength(2);
  expect(detail.getByText("Failed: model_unavailable")).toBeTruthy();
  const back = detail.getByRole("link", { name: "Back to the list" });
  expect(back.getAttribute("href")).toBe(`/agents/${APP}/conversations`);
});

it("shows what a background job posted as an answer without a question", async () => {
  query = `conversation=${id(1)}`;
  const posted: LoggedMessageResponse = {
    ...answered,
    query: "",
    answer: "Refund ready.",
    tool_calls: [],
    attachments: [],
  };
  open(() => [row(1)], { conversation: row(1), messages: [posted] });

  const detail = within(await screen.findByRole("region", { name: "Conversation" }));
  await detail.findByText("Refund ready.");
  expect(detail.getByText("Posted by a background job")).toBeTruthy();
  expect(detail.queryByText("User")).toBeNull();
  expect(detail.queryByRole("button", { name: /question set/i })).toBeNull();
});
