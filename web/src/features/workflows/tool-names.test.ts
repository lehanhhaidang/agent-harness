import { describe, expect, it } from "vitest";

import type { McpServerResponse, ToolImportResponse, ToolPluginResponse } from "@/shared/api";

import { mcpToolName, workflowToolChoices } from "./tool-names";

describe("workflowToolChoices", () => {
  it("lists built-in tools, enabled API operations, and approved MCP tools", () => {
    const plugins = [{ label: "Time", tools: [{ name: "current_time" }] }] as ToolPluginResponse[];
    const imports = [
      {
        name: "Shop API",
        operations: [{ tool_name: "http__shop__get_order" }, { tool_name: null }],
      },
    ] as ToolImportResponse[];
    const servers = [
      {
        name: "Daily Jobs MCP",
        identifier: "daily_jobs_mcp",
        tools: [
          { name: "run_crawl", status: "approved" },
          { name: "save_master_data", status: "pending" },
        ],
      },
    ] as McpServerResponse[];

    expect(workflowToolChoices(plugins, imports, servers)).toEqual([
      { name: "current_time", from: "Time" },
      { name: "http__shop__get_order", from: "Shop API" },
      { name: "daily_jobs_mcp__run_crawl", from: "Daily Jobs MCP" },
    ]);
  });

  it("names MCP tools as the API does and leaves out names too long to match", () => {
    expect(mcpToolName("jobs", "get.status")).toBe("jobs__get_status");
    expect(mcpToolName("jobs", "x".repeat(60))).toBeNull();
  });
});
