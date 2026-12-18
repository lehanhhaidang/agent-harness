import { describe, expect, it } from "vitest";

import type { KnowledgeBaseResponse } from "@/shared/api";

import { formatChunkingSummary, sameChunking } from "./knowledge-settings-compare";

const LABELS = {
  general: "General",
  parentChild: "Parent-child",
  fullDoc: "Whole document",
};

describe("sameChunking", () => {
  const general: KnowledgeBaseResponse["chunking"] = {
    mode: "general",
    max_chars: 500,
    overlap_chars: 50,
  };
  const parentChild: KnowledgeBaseResponse["chunking"] = {
    mode: "parent_child",
    parent_mode: "paragraph",
    parent_max_chars: 1024,
    child_max_chars: 512,
  };

  it("treats switching chunk mode as changed even with default sizes", () => {
    expect(sameChunking(parentChild, general)).toBe(false);
    expect(sameChunking(general, parentChild)).toBe(false);
  });

  it("matches identical settings in the same mode", () => {
    expect(sameChunking({ ...general }, general)).toBe(true);
    expect(sameChunking({ ...parentChild }, parentChild)).toBe(true);
  });

  it("detects parameter changes within the same mode", () => {
    expect(sameChunking({ ...general, max_chars: 800 }, general)).toBe(false);
    expect(sameChunking({ ...parentChild, parent_mode: "full_document" }, parentChild)).toBe(false);
  });
});

describe("formatChunkingSummary", () => {
  it("formats general, paragraph parent-child, and full-document parent-child summaries", () => {
    expect(
      formatChunkingSummary({ mode: "general", max_chars: 1200, overlap_chars: 100 }, LABELS),
    ).toBe("General (1200 / 100)");
    expect(
      formatChunkingSummary(
        {
          mode: "parent_child",
          parent_mode: "paragraph",
          parent_max_chars: 1024,
          child_max_chars: 512,
        },
        LABELS,
      ),
    ).toBe("Parent-child (1024 / 512)");
    expect(
      formatChunkingSummary(
        {
          mode: "parent_child",
          parent_mode: "full_document",
          parent_max_chars: 1024,
          child_max_chars: 256,
        },
        LABELS,
      ),
    ).toBe("Parent-child (Whole document / 256)");
  });
});
