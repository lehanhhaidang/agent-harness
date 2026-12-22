import { describe, expect, it } from "vitest";

import type { McpServerResponse, ToolImportResponse, ToolPluginResponse } from "@/shared/api";

import { mcpToolName, workflowToolChoices } from "./tool-names";

describe("workflowToolChoices", () => {
  it("lists built-in tools, enabled API operations, and approved MCP tools", () => {
    const plugins = [
      {
        label: "Time",
        tools: [{ name: "current_time", label: "Current time", description: "Now" }],
      },
    ] as ToolPluginResponse[];
    const imports = [
      {
        name: "Shop API",
        operations: [
          {
            tool_name: "http__shop__get_order",
            operation_id: "getOrder",
            description: "",
            method: "GET",
            path: "/orders/{id}",
            parameters: { properties: { id: {}, full: {} }, required: ["id"] },
          },
          { tool_name: null },
        ],
      },
    ] as unknown as ToolImportResponse[];
    const servers = [
      {
        name: "Daily Jobs MCP",
        identifier: "daily_jobs_mcp",
        tools: [
          {
            name: "run_crawl",
            status: "approved",
            approved_definition: {
              description: "Crawl",
              inputSchema: { properties: { queries: {} }, required: ["queries"] },
            },
          },
          { name: "save_master_data", status: "pending" },
        ],
      },
    ] as unknown as McpServerResponse[];

    expect(workflowToolChoices(plugins, imports, servers)).toEqual([
      {
        name: "current_time",
        label: "Current time",
        from: "Time",
        description: "Now",
        parameters: [],
        required: [],
      },
      {
        name: "http__shop__get_order",
        label: "getOrder",
        from: "Shop API",
        description: "GET /orders/{id}",
        parameters: ["id", "full"],
        required: ["id"],
      },
      {
        name: "daily_jobs_mcp__run_crawl",
        label: "run_crawl",
        from: "Daily Jobs MCP",
        description: "Crawl",
        parameters: ["queries"],
        required: ["queries"],
      },
    ]);
  });

  it("names MCP tools as the API does and leaves out names too long to match", () => {
    expect(mcpToolName("jobs", "get.status")).toBe("jobs__get_status");
    expect(mcpToolName("jobs", "x".repeat(60))).toBeNull();
  });
});
