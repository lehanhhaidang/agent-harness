// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { ComboboxInput } from "./combobox";
import { DialogContent, DialogRoot } from "./dialog";
import { Field } from "./field";

afterEach(cleanup);

function show(initial = "alpha") {
  const picked = vi.fn<(value: string) => void>();
  const committed = vi.fn<(value: string) => void>();
  function Harness() {
    const [value, setValue] = useState(initial);
    return (
      <DialogRoot open>
        <DialogContent title="Pick">
          <Field label="Model">
            <ComboboxInput
              name="model"
              value={value}
              options={["alpha", "beta", "alphabet"]}
              onValueChange={setValue}
              onSelectOption={picked}
              onCommit={committed}
            />
          </Field>
        </DialogContent>
      </DialogRoot>
    );
  }
  render(<Harness />);
  return {
    picked,
    committed,
    input: document.querySelector<HTMLInputElement>('input[name="model"]')!,
  };
}

const options = () => screen.queryAllByRole("option").map((item) => item.textContent);

it("lists every option outside the dialog, and narrows them once the user types", () => {
  const { input } = show();
  fireEvent.mouseDown(input);
  expect(options()).toEqual(["alpha", "beta", "alphabet"]);
  expect(screen.getByRole("dialog").contains(screen.getByRole("listbox"))).toBe(false);

  fireEvent.change(input, { target: { value: "alphab" } });
  expect(options()).toEqual(["alphabet", "Use “alphab”"]);
});

it("takes a clicked option", () => {
  const { input, picked } = show();
  fireEvent.mouseDown(input);
  fireEvent.click(screen.getByRole("option", { name: "beta" }));
  expect(input.value).toBe("beta");
  expect(picked).toHaveBeenCalledWith("beta");
  expect(options()).toEqual([]);
});

it("commits typed text on Enter, and keeps it when Escape is pressed", () => {
  const { input, committed } = show();
  fireEvent.change(input, { target: { value: "mine" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(committed).toHaveBeenCalledWith("mine");

  fireEvent.keyDown(input, { key: "Escape" });
  expect(input.value).toBe("mine");
});
