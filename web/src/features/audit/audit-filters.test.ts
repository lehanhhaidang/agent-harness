import { describe, expect, it } from "vitest";

import { dayEnd, dayStart, exportHref } from "./audit-filters";

describe("audit filters", () => {
  it("covers the whole last day", () => {
    const [start, end] = [dayStart("2026-12-10"), dayEnd("2026-12-10")];

    expect(Date.parse(end ?? "") - Date.parse(start ?? "")).toBe(24 * 3600 * 1000);
    expect([dayStart(""), dayEnd("")]).toEqual([undefined, undefined]);
  });

  it("exports with the filters that are set", () => {
    expect(exportHref({ tool: "a&b", action: undefined })).toBe(
      "/console/api/audit-events/export?tool=a%26b",
    );
    expect(exportHref({})).toBe("/console/api/audit-events/export");
  });
});
