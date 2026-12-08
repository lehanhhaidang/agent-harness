import { describe, expect, it } from "vitest";

import { safeNextPath } from "./safe-next-path";

describe("safeNextPath", () => {
  it("keeps safe internal relative paths", () => {
    expect(safeNextPath("/s/abc123def456")).toBe("/s/abc123def456");
    expect(safeNextPath("  /s/abc123def456?lang=vi  ")).toBe("/s/abc123def456?lang=vi");
  });

  it("falls back when empty or pointing off-origin", () => {
    expect(safeNextPath(undefined)).toBe("/apps");
    expect(safeNextPath("")).toBe("/apps");
    expect(safeNextPath("https://evil.example/phish")).toBe("/apps");
    expect(safeNextPath("//evil.example/phish")).toBe("/apps");
    expect(safeNextPath("/\\evil.example")).toBe("/apps");
    expect(safeNextPath("javascript:alert(1)")).toBe("/apps");
  });

  it("falls back on control characters that browsers strip from URLs", () => {
    expect(safeNextPath("/\t/evil.example")).toBe("/apps");
    expect(safeNextPath("/\n/evil.example")).toBe("/apps");
    expect(safeNextPath("/\r/evil.example")).toBe("/apps");
    expect(safeNextPath("/\u0000/evil.example")).toBe("/apps");
  });
});
