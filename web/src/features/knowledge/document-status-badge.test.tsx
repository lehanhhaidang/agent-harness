import { describe, expect, it } from "vitest";

import { embeddingProgressPercent } from "./document-status-badge";

describe("embeddingProgressPercent", () => {
  it("computes clamped percentage only during embedding with positive total", () => {
    expect(embeddingProgressPercent("embedding", { done: 0, total: 5300 })).toBe(0);
    expect(embeddingProgressPercent("embedding", { done: 2400, total: 5300 })).toBe(45);
    expect(embeddingProgressPercent("embedding", { done: 5300, total: 5300 })).toBe(100);
    expect(embeddingProgressPercent("embedding", { done: 6000, total: 5300 })).toBe(100);
  });

  it("returns null for non-embedding statuses or missing progress", () => {
    expect(embeddingProgressPercent("pending", { done: 10, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("queued", { done: 10, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("parsing", { done: 10, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("chunking", { done: 10, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("ready", { done: 100, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("cancelled", { done: 50, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("error", { done: 10, total: 100 })).toBeNull();
    expect(embeddingProgressPercent("embedding", null)).toBeNull();
    expect(embeddingProgressPercent("embedding", undefined)).toBeNull();
    expect(embeddingProgressPercent("embedding", { done: 0, total: 0 })).toBeNull();
  });
});
