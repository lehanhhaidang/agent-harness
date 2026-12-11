// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { Disclosure } from "./disclosure";

afterEach(cleanup);

describe("Disclosure", () => {
  it("starts closed, keeps fields mounted, and opens on click", () => {
    render(
      <form>
        <Disclosure title="Advanced">
          <input name="hidden_field" defaultValue="kept" />
        </Disclosure>
      </form>,
    );
    const trigger = screen.getByRole("button", { name: "Advanced" });
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    const form = document.querySelector("form") as HTMLFormElement;
    expect(new FormData(form).get("hidden_field")).toBe("kept");

    fireEvent.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
  });

  it("opens by default when asked and shows the badge", () => {
    render(
      <Disclosure title="Advanced" badge="Needs attention" defaultOpen>
        <p>Body</p>
      </Disclosure>,
    );
    expect(screen.getByRole("button").getAttribute("aria-expanded")).toBe("true");
    expect(screen.getByText("Needs attention")).toBeTruthy();
  });
});
