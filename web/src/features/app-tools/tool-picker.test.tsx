// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { AvailableToolResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { ToolPicker } from "./tool-picker";

afterEach(cleanup);

function availableTool(
  overrides: Partial<AvailableToolResponse> & { tool: string },
): AvailableToolResponse {
  return {
    source: "mcp",
    description: `Description for ${overrides.tool}`,
    parameters: {},
    settings_schema: [],
    suggested_policy: { mode: "allow", condition: null },
    attached: false,
    unavailable: null,
    ...overrides,
  } as AvailableToolResponse;
}

function Harness({
  tools,
  onConfigure = vi.fn<(tool: AvailableToolResponse) => void>(),
  onAttachMany = vi.fn<(tools: AvailableToolResponse[]) => void>(),
}: {
  tools: AvailableToolResponse[];
  onConfigure?: (tool: AvailableToolResponse) => void;
  onAttachMany?: (tools: AvailableToolResponse[]) => void;
}) {
  const [selected, setSelected] = useState<Set<string>>(() => new Set());
  return (
    <I18nextProvider i18n={createI18n("en")}>
      <ToolPicker
        tools={tools}
        selected={selected}
        pending={false}
        error={null}
        onSelectedChange={setSelected}
        onConfigure={onConfigure}
        onAttachMany={onAttachMany}
      />
    </I18nextProvider>
  );
}

describe("Agent ToolPicker grid", () => {
  it("filters by source, search, and hide-attached, and bulk-attaches checked tools", () => {
    const onAttachMany = vi.fn<(tools: AvailableToolResponse[]) => void>();
    const tools = [
      availableTool({ tool: "github__list_issues", source: "mcp" }),
      availableTool({ tool: "github__create_issue", source: "mcp" }),
      availableTool({ tool: "github__close_issue", source: "mcp", attached: true }),
      availableTool({ tool: "web_search", source: "native" }),
    ];
    render(<Harness tools={tools} onAttachMany={onAttachMany} />);

    // Filter to MCP source
    fireEvent.click(screen.getByRole("button", { name: /MCP server \(3\)/ }));
    expect(screen.queryByText("web_search")).toBeNull();
    expect(screen.getByText("github__close_issue")).toBeTruthy();

    // Hide already attached tools
    fireEvent.click(screen.getByRole("checkbox", { name: "Hide attached" }));
    expect(screen.queryByText("github__close_issue")).toBeNull();

    // Select shown checks the 2 selectable MCP tools
    fireEvent.click(screen.getByRole("button", { name: "Select shown" }));
    const attachButton = screen.getByRole("button", { name: "Attach 2 tools" });
    fireEvent.click(attachButton);

    expect(onAttachMany).toHaveBeenCalledWith([tools[0], tools[1]]);
  });

  it("keeps tools with required settings out of bulk selection and routes them to Configure", () => {
    const onConfigure = vi.fn<(tool: AvailableToolResponse) => void>();
    const setupTool = availableTool({
      tool: "send_email",
      source: "native",
      settings_schema: [
        {
          name: "api_key",
          label: "API key",
          type: "secret",
          required: true,
          default: null,
          help: null,
          placeholder: null,
          options: [],
          is_address: false,
        },
      ],
    });
    const plainTool = availableTool({ tool: "github__list_issues", source: "mcp" });
    render(<Harness tools={[setupTool, plainTool]} onConfigure={onConfigure} />);

    expect(screen.getByText("Needs settings")).toBeTruthy();

    // Select shown only selects plainTool (not setupTool)
    fireEvent.click(screen.getByRole("button", { name: "Select shown" }));
    expect(screen.getByRole("button", { name: "Attach 1 tool" })).toBeTruthy();

    // Clicking Configure on setupTool calls onConfigure with it
    const configureButtons = screen.getAllByRole("button", { name: "Configure" });
    fireEvent.click(configureButtons[0]!);
    expect(onConfigure).toHaveBeenCalledWith(setupTool);
  });
});
