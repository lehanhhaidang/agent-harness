// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { SelectField } from "./select";

afterEach(cleanup);

function chooseOption(name: string) {
  const option = screen.getByRole("option", { name });
  fireEvent.pointerDown(option);
  fireEvent.click(option);
}

describe("SelectField", () => {
  it("shows the selected option label, including empty string options, and writes FormData", () => {
    const onSubmit = vi.fn<(values: FormData) => FormDataEntryValue | null>((values) =>
      values.get("provider"),
    );
    render(
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(new FormData(event.currentTarget));
        }}
      >
        <SelectField
          name="provider"
          label="Provider"
          defaultValue=""
          options={[
            { value: "", label: "None" },
            { value: "openai", label: "OpenAI" },
          ]}
        />
        <button type="submit">Save</button>
      </form>,
    );

    const trigger = screen.getByRole("combobox", { name: "Provider" });
    expect(trigger.textContent).toContain("None");

    fireEvent.click(trigger);
    chooseOption("OpenAI");
    expect(trigger.textContent).toContain("OpenAI");

    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(onSubmit).toHaveReturnedWith("openai");
  });

  it("calls onValueChange when controlled", () => {
    const onChange = vi.fn<(value: string) => void>();
    render(
      <SelectField
        label="Span"
        value="7"
        onValueChange={onChange}
        options={[
          { value: "7", label: "Last 7 days" },
          { value: "30", label: "Last 30 days" },
        ]}
      />,
    );

    const trigger = screen.getByRole("combobox", { name: "Span" });
    expect(trigger.textContent).toContain("Last 7 days");

    fireEvent.click(trigger);
    chooseOption("Last 30 days");
    expect(onChange).toHaveBeenCalledWith("30");
  });
});
