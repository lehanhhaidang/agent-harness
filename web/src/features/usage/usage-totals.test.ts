import { describe, expect, it } from "vitest";

import { totalUsage } from "./usage-totals";

const day = (date: string, messages: number, tokens: number) => ({
  day: date,
  messages,
  failed: 1,
  input_tokens: tokens,
  output_tokens: tokens * 2,
  cache_read_tokens: 0,
  cache_write_tokens: 3,
});

describe("totalUsage", () => {
  it("sums every counter", () => {
    expect(totalUsage([day("2026-12-01", 2, 10), day("2026-12-02", 5, 100)])).toEqual({
      messages: 7,
      failed: 2,
      input_tokens: 110,
      output_tokens: 220,
      cache_read_tokens: 0,
      cache_write_tokens: 6,
    });
  });

  it("is zero for an empty span", () => {
    expect(totalUsage([]).messages).toBe(0);
  });
});
