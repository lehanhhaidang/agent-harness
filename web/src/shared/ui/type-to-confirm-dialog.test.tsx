// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { TypeToConfirmDialog } from "./type-to-confirm-dialog";

afterEach(cleanup);

describe("TypeToConfirmDialog", () => {
  it("keeps confirm disabled until the exact expected text is typed, and calls onCancel when dismissed", () => {
    const onConfirm = vi.fn<() => void>();
    const onCancel = vi.fn<() => void>();
    const onOpenChange = vi.fn<(open: boolean) => void>();

    render(
      <TypeToConfirmDialog
        open
        onOpenChange={onOpenChange}
        title="Re-index 5 documents?"
        description="All documents will be re-indexed."
        expectedText="Company Docs"
        promptLabel='Type "Company Docs" to confirm'
        confirmLabel="Confirm and re-index"
        cancelLabel="Cancel"
        variant="primary"
        onConfirm={onConfirm}
        onCancel={onCancel}
      />,
    );

    const confirmBtn = screen.getByRole("button", { name: "Confirm and re-index" });
    const input = screen.getByRole("textbox", { name: 'Type "Company Docs" to confirm' });

    expect(
      confirmBtn.hasAttribute("disabled") || confirmBtn.getAttribute("data-disabled") !== null,
    ).toBe(true);

    fireEvent.change(input, { target: { value: "company docs" } });
    expect(
      confirmBtn.hasAttribute("disabled") || confirmBtn.getAttribute("data-disabled") !== null,
    ).toBe(true);

    fireEvent.change(input, { target: { value: "Company Docs" } });
    fireEvent.click(confirmBtn);
    expect(onConfirm).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(onCancel).toHaveBeenCalledTimes(1);
    expect(onOpenChange).toHaveBeenCalledWith(false);
  });
});
