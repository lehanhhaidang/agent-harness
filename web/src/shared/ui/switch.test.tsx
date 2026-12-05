// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { Switch } from "./switch";

afterEach(cleanup);

describe("Switch", () => {
  it("toggles checked state and calls onCheckedChange", () => {
    const onChange = vi.fn<(checked: boolean) => void>();
    render(<Switch aria-label="Dark mode" defaultChecked onCheckedChange={onChange} />);

    const toggle = screen.getByRole("switch", { name: "Dark mode" });
    expect(toggle.getAttribute("aria-checked")).toBe("true");

    fireEvent.click(toggle);
    expect(toggle.getAttribute("aria-checked")).toBe("false");
    expect(onChange).toHaveBeenCalledWith(false, expect.anything());
  });
});
