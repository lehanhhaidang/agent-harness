import type { McpServerResponse, ToolImportResponse, ToolPluginResponse } from "@/shared/api";

/** A tool a workflow Tool step can call, with where it comes from (for the picker's hint). */
export type ToolChoice = { name: string; from: string };

const MAX_NAME = 64;
const UNSAFE = /[^a-zA-Z0-9_-]/g;

/**
 * The name an MCP tool has in the workspace: `<server identifier>__<tool>`, as the API builds it
 * (`domain/tools/naming.py`). Names past 64 characters get a hash suffix there; they are left out here.
 */
export function mcpToolName(identifier: string, tool: string): string | null {
  const name = `${identifier}__${tool}`.replace(UNSAFE, "_");
  return name.length <= MAX_NAME ? name : null;
}

/** Every tool a workflow can call: built-in tools, imported API operations, and approved MCP tools. */
export function workflowToolChoices(
  plugins: ToolPluginResponse[],
  imports: ToolImportResponse[],
  servers: McpServerResponse[],
): ToolChoice[] {
  const builtIn = plugins.flatMap((plugin) =>
    plugin.tools.map((tool) => ({ name: tool.name, from: plugin.label })),
  );
  const apis = imports.flatMap((item) =>
    item.operations.flatMap((operation) =>
      operation.tool_name ? [{ name: operation.tool_name, from: item.name }] : [],
    ),
  );
  const mcp = servers.flatMap((server) =>
    server.tools.flatMap((tool) => {
      const name = tool.status === "approved" ? mcpToolName(server.identifier, tool.name) : null;
      return name ? [{ name, from: server.name }] : [];
    }),
  );
  return [...builtIn, ...apis, ...mcp];
}
