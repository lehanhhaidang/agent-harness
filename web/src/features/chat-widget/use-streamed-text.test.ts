// @vitest-environment jsdom
import { act, cleanup, renderHook } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { useStreamedText } from "./use-streamed-text";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

describe("useStreamedText", () => {
  it("returns the full text at once when not streaming", () => {
    const { result } = renderHook(({ text, streaming }) => useStreamedText(text, streaming), {
      initialProps: { text: "Hello world", streaming: false },
    });
    expect(result.current).toBe("Hello world");
  });

  it("reveals buffered text across animation frames and flushes when streaming ends", () => {
    const callbacks: FrameRequestCallback[] = [];
    vi.spyOn(globalThis, "requestAnimationFrame").mockImplementation((cb) => {
      callbacks.push(cb);
      return callbacks.length;
    });
    vi.spyOn(globalThis, "cancelAnimationFrame").mockImplementation(() => {});

    const { result, rerender } = renderHook(
      ({ text, streaming }) => useStreamedText(text, streaming),
      { initialProps: { text: "Hello world!", streaming: true } },
    );

    expect(result.current).toBe("");
    act(() => {
      callbacks.shift()?.(16);
    });
    expect(result.current.length).toBeGreaterThan(0);
    expect(result.current.length).toBeLessThan("Hello world!".length);

    rerender({ text: "Hello world!", streaming: false });
    expect(result.current).toBe("Hello world!");

    rerender({ text: "Hello world! More", streaming: true });
    expect(result.current).toBe("Hello world!");
  });
});
