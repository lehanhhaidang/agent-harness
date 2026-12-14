// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ComponentProps } from "react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { RouteTabs } from "./route-tabs";

let mockedPathname = "/tools";

vi.mock("next/navigation", () => ({
  usePathname: () => mockedPathname,
}));

vi.mock("next/link", () => ({
  default: ({ href, onClick, children, ...props }: ComponentProps<"a"> & { href: string }) => (
    <a
      href={href}
      onClick={(event) => {
        event.preventDefault();
        onClick?.(event);
      }}
      {...props}
    >
      {children}
    </a>
  ),
}));

afterEach(() => {
  cleanup();
  mockedPathname = "/tools";
});

describe("RouteTabs", () => {
  const items = [
    { href: "/tools", label: "Built-in", active: true },
    { href: "/tools/mcp", label: "MCP", active: false },
    { href: "/tools/apis", label: "APIs", active: false },
  ];

  it("marks only the active route with aria-current=page", () => {
    render(<RouteTabs ariaLabel="Tool sources" items={items} />);

    expect(screen.getByRole("link", { name: "Built-in" }).getAttribute("aria-current")).toBe(
      "page",
    );
    expect(screen.getByRole("link", { name: "MCP" }).getAttribute("aria-current")).toBeNull();
  });

  it("highlights the clicked tab optimistically on plain left-click but ignores modified clicks", () => {
    render(<RouteTabs ariaLabel="Workspace" variant="pill" items={items} />);

    const mcp = screen.getByRole("link", { name: "MCP" });
    const apis = screen.getByRole("link", { name: "APIs" });

    // Modified click (Ctrl+Click to open in new tab) does not move the optimistic highlight.
    fireEvent.click(apis, { button: 0, ctrlKey: true });
    expect(apis.className).toContain("text-muted");

    // Plain left-click optimistically highlights the target tab right away.
    fireEvent.click(mcp, { button: 0 });
    expect(mcp.className).toContain("text-foreground");
  });
});
