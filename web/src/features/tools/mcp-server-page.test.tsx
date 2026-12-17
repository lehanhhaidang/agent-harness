// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { McpServerResponse, McpToolResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { ReviewPanel } from "./mcp-server-page";

const mutateMock = vi.fn<(...args: unknown[]) => void>();

vi.mock("./tool-queries", () => ({
  useApproveMcpTools: () => ({ mutate: mutateMock, isPending: false, isError: false, error: null }),
  useMcpServer: () => ({ data: undefined, isError: false, error: null }),
}));

afterEach(() => {
  cleanup();
  mutateMock.mockReset();
});

function mcpTool(overrides: Partial<McpToolResponse> & { name: string }): McpToolResponse {
  return {
    status: "pending",
    definition_hash: `hash-${overrides.name}`,
    definition: {
      description: `Description for ${overrides.name}`,
      inputSchema: { type: "object", properties: { query: { type: "string" } } },
    },
    approved_definition: null,
    hints: { read_only: false, destructive: false },
    ...overrides,
  } as McpToolResponse;
}

function mcpServer(tools: McpToolResponse[]): McpServerResponse {
  return {
    id: "srv-1",
    identifier: "github",
    name: "GitHub",
    url: "https://mcp.example.com",
    auth: "none",
    grant: "authorization_code",
    status: "pending_review",
    timeout_seconds: 30,
    headers: {},
    client_id: "",
    tools,
  } as McpServerResponse;
}

function show(tools: McpToolResponse[]) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <QueryClientProvider client={client}>
      <ToastProvider>
        <I18nextProvider i18n={createI18n("en")}>
          <ReviewPanel server={mcpServer(tools)} />
        </I18nextProvider>
      </ToastProvider>
    </QueryClientProvider>,
  );
}

describe("MCP ReviewPanel card grid", () => {
  it("orders changed and pending tools ahead of approved ones and filters by search and status", () => {
    show([
      mcpTool({ name: "list_issues", status: "approved" }),
      mcpTool({ name: "create_pr", status: "pending" }),
      mcpTool({
        name: "delete_repo",
        status: "changed",
        approved_definition: { description: "Old description" },
      }),
    ]);

    const checkboxes = screen.getAllByRole("checkbox");
    expect(checkboxes).toHaveLength(3);
    // Order: changed -> pending -> approved
    expect(checkboxes[0]?.closest("label")?.textContent).toContain("delete_repo");
    expect(checkboxes[1]?.closest("label")?.textContent).toContain("create_pr");
    expect(checkboxes[2]?.closest("label")?.textContent).toContain("list_issues");

    // Filter to Needs review
    fireEvent.click(screen.getByRole("button", { name: /Needs review/ }));
    expect(screen.getAllByRole("checkbox")).toHaveLength(2);
    expect(screen.queryByText("list_issues")).toBeNull();

    // Search within Needs review
    fireEvent.change(screen.getByPlaceholderText("Search tools"), { target: { value: "delete" } });
    expect(screen.getAllByRole("checkbox")).toHaveLength(1);
    expect(screen.getByText("delete_repo")).toBeTruthy();
  });

  it("opens the diff dialog for changed tools and lets the admin approve from inside it", () => {
    show([
      mcpTool({
        name: "delete_repo",
        status: "changed",
        definition: { description: "Deletes any repo immediately", inputSchema: {} },
        approved_definition: { description: "Deletes a repo", inputSchema: {} },
      }),
    ]);

    fireEvent.click(screen.getByRole("button", { name: "View changes" }));
    expect(screen.getByText("Approved version")).toBeTruthy();
    expect(screen.getByText("New version")).toBeTruthy();

    fireEvent.click(screen.getByRole("checkbox", { name: "Approve this tool" }));
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    fireEvent.click(screen.getByRole("button", { name: "Approve selected (1)" }));

    expect(mutateMock).toHaveBeenCalledWith(
      {
        path: { server_id: "srv-1" },
        body: { tools: [{ name: "delete_repo", definition_hash: "hash-delete_repo" }] },
      },
      expect.any(Object),
    );
  });

  it("selects and clears only the currently filtered tools", () => {
    show([
      mcpTool({ name: "list_issues", status: "approved" }),
      mcpTool({ name: "create_issue", status: "pending" }),
      mcpTool({ name: "search_code", status: "pending" }),
    ]);

    fireEvent.change(screen.getByPlaceholderText("Search tools"), { target: { value: "issue" } });
    fireEvent.click(screen.getByRole("button", { name: "Select all" }));
    // Both list_issues (already checked) and create_issue are now selected; search_code stays unchecked.
    expect(screen.getByRole("button", { name: "Approve selected (2)" })).toBeTruthy();

    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    expect(screen.getByRole("button", { name: "Approve selected (0)" })).toBeTruthy();
  });
});
