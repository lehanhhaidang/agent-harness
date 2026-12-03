import type { DailyUsageResponse } from "@/shared/api";

export type UsageTotals = Omit<DailyUsageResponse, "day">;

/** Sums the daily rows of a span. */
export function totalUsage(rows: DailyUsageResponse[]): UsageTotals {
  return rows.reduce<UsageTotals>(
    (sum, row) => ({
      messages: sum.messages + row.messages,
      failed: sum.failed + row.failed,
      input_tokens: sum.input_tokens + row.input_tokens,
      output_tokens: sum.output_tokens + row.output_tokens,
      cache_read_tokens: sum.cache_read_tokens + row.cache_read_tokens,
      cache_write_tokens: sum.cache_write_tokens + row.cache_write_tokens,
    }),
    {
      messages: 0,
      failed: 0,
      input_tokens: 0,
      output_tokens: 0,
      cache_read_tokens: 0,
      cache_write_tokens: 0,
    },
  );
}
