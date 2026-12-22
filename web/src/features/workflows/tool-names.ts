import type { McpServerResponse, ToolImportResponse, ToolPluginResponse } from "@/shared/api";

/** A tool a workflow Tool step can call, with where it comes from (the picker's group). */
export type ToolChoice = {
  name: string;
  /** What the picker shows; the name is only what is saved. */
  label: string;
  from: string;
  description: string;
  /** The arguments it takes, and those it cannot run without. */
  parameters: string[];
  required: string[];
};

function argumentsOf(schema: unknown): Pick<ToolChoice, "parameters" | "required"> {
  const { properties, required } = (schema ?? {}) as { properties?: object; required?: unknown };
  const parameters = Object.keys(properties ?? {});
  const needed = Array.isArray(required) ? required : [];
  return { parameters, required: parameters.filter((name) => needed.includes(name)) };
}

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
    plugin.tools.map((tool) => ({
      name: tool.name,
      label: tool.label || tool.name,
      from: plugin.label,
      description: tool.description,
      ...argumentsOf(tool.parameters),
    })),
  );
  const apis = imports.flatMap((item) =>
    item.operations.flatMap((operation) =>
      operation.tool_name
        ? [
            {
              name: operation.tool_name,
              label: operation.operation_id,
              from: item.name,
              description: operation.description || `${operation.method} ${operation.path}`,
              ...argumentsOf(operation.parameters),
            },
          ]
        : [],
    ),
  );
  const mcp = servers.flatMap((server) =>
    server.tools.flatMap((tool) => {
      const name = tool.status === "approved" ? mcpToolName(server.identifier, tool.name) : null;
      if (!name) return [];
      const { description, inputSchema } = tool.approved_definition ?? tool.definition;
      return [
        {
          name,
          label: tool.name,
          from: server.name,
          description: typeof description === "string" ? description : "",
          ...argumentsOf(inputSchema),
        },
      ];
    }),
  );
  return [...builtIn, ...apis, ...mcp];
}
