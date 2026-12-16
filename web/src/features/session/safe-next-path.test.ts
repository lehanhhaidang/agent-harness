import { describe, expect, it } from "vitest";

import { safeNextPath } from "./safe-next-path";

describe("safeNextPath", () => {
  it("keeps safe internal relative paths", () => {
    expect(safeNextPath("/s/abc123def456")).toBe("/s/abc123def456");
    expect(safeNextPath("  /s/abc123def456?lang=vi  ")).toBe("/s/abc123def456?lang=vi");
  });

  it("falls back when empty or pointing off-origin", () => {
    expect(safeNextPath(undefined)).toBe("/agents");
    expect(safeNextPath("")).toBe("/agents");
    expect(safeNextPath("https://evil.example/phish")).toBe("/agents");
    expect(safeNextPath("//evil.example/phish")).toBe("/agents");
    expect(safeNextPath("/\\evil.example")).toBe("/agents");
    expect(safeNextPath("javascript:alert(1)")).toBe("/agents");
  });

  it("falls back on control characters that browsers strip from URLs", () => {
    expect(safeNextPath("/\t/evil.example")).toBe("/agents");
    expect(safeNextPath("/\n/evil.example")).toBe("/agents");
    expect(safeNextPath("/\r/evil.example")).toBe("/agents");
    expect(safeNextPath("/\u0000/evil.example")).toBe("/agents");
  });
});
