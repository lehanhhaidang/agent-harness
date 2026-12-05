// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { FieldSkeleton, PanelSkeleton, Skeleton, SkeletonLines, TableSkeleton } from "./skeleton";

afterEach(cleanup);

describe("Skeleton", () => {
  it("applies default h-4 and w-full when no size classes are passed", () => {
    const { container } = render(<Skeleton />);
    const bar = container.firstElementChild;
    expect(bar?.getAttribute("aria-hidden")).toBe("true");
    expect(bar?.className).toContain("h-4");
    expect(bar?.className).toContain("w-full");
  });

  it("omits default h-4 and w-full when custom height, width, or size classes are passed", () => {
    const { container, rerender } = render(<Skeleton className="h-8 w-48" />);
    expect(container.firstElementChild?.className).toContain("h-8");
    expect(container.firstElementChild?.className).toContain("w-48");
    expect(container.firstElementChild?.className).not.toContain("h-4");
    expect(container.firstElementChild?.className).not.toContain("w-full");

    rerender(<Skeleton className="size-8" />);
    expect(container.firstElementChild?.className).toContain("size-8");
    expect(container.firstElementChild?.className).not.toContain("h-4");
    expect(container.firstElementChild?.className).not.toContain("w-full");
  });

  it("exposes accessible status regions for SkeletonLines, TableSkeleton, and labelled PanelSkeleton", () => {
    const { rerender } = render(<SkeletonLines rows={4} label="Loading items" />);
    const lines = screen.getByRole("status", { name: "Loading items" });
    expect(lines.children).toHaveLength(4);

    rerender(<TableSkeleton rows={2} columns={3} label="Loading table" />);
    const table = screen.getByRole("status", { name: "Loading table" });
    expect(table.children).toHaveLength(2);

    rerender(<PanelSkeleton label="Loading panel" />);
    expect(screen.getByRole("status", { name: "Loading panel" })).toBeDefined();
  });

  it("preserves hidden FormData value in FieldSkeleton while loading", () => {
    const { container } = render(
      <form>
        <FieldSkeleton
          name="provider"
          defaultValue="openai"
          label="Provider"
          description="Pick one"
        />
      </form>,
    );
    const form = container.querySelector("form")!;
    expect(new FormData(form).get("provider")).toBe("openai");
    expect(screen.getByText("Provider")).toBeDefined();
    expect(screen.getByText("Pick one")).toBeDefined();
  });
});
