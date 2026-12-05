// @vitest-environment jsdom
import { act, cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Panel } from "./page";
import { MIN_SAVING_MS, SAVED_VISIBLE_MS, useSaveIndicator } from "./save-status";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

function Harness() {
  const { status, markSaving, markSaved, markIdle } = useSaveIndicator();
  return (
    <Panel title="Embedding" saveState={status} savingLabel="Saving…" savedLabel="Saved">
      <button type="button" onClick={markSaving}>
        Start
      </button>
      <button type="button" onClick={markSaved}>
        Done
      </button>
      <button type="button" onClick={markIdle}>
        Reset
      </button>
    </Panel>
  );
}

describe("Panel save overlay and useSaveIndicator", () => {
  it("shows Saving… then briefly Saved in the same overlay pill before closing", () => {
    vi.useFakeTimers();
    render(<Harness />);

    expect(screen.queryByRole("status")).toBeNull();

    act(() => {
      screen.getByRole("button", { name: "Start" }).click();
    });
    expect(screen.getByRole("status").textContent).toContain("Saving…");

    act(() => {
      screen.getByRole("button", { name: "Done" }).click();
    });
    expect(screen.getByRole("status").textContent).toContain("Saving…");

    act(() => {
      vi.advanceTimersByTime(MIN_SAVING_MS);
    });
    expect(screen.getByRole("status").textContent).toContain("Saved");

    act(() => {
      vi.advanceTimersByTime(SAVED_VISIBLE_MS);
    });
    expect(screen.queryByRole("status")).toBeNull();
  });
});
