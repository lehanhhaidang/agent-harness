// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { CheckboxField } from "./checkbox";
import { formChecked } from "./form-values";

afterEach(cleanup);

describe("CheckboxField", () => {
  it("submits single boolean fields and multi-value lists through FormData", () => {
    const onSubmit = vi.fn<(form: FormData) => { enabled: boolean; roles: FormDataEntryValue[] }>(
      (form) => ({
        enabled: formChecked(form, "enabled"),
        roles: form.getAll("role_ids"),
      }),
    );

    render(
      <form
        onSubmit={(event) => {
          event.preventDefault();
          onSubmit(new FormData(event.currentTarget));
        }}
      >
        <CheckboxField name="enabled" label="Enabled" />
        <CheckboxField name="role_ids" value="r1" label="HR" defaultChecked />
        <CheckboxField name="role_ids" value="r2" label="Sales" />
        <button type="submit">Save</button>
      </form>,
    );

    fireEvent.click(screen.getByRole("checkbox", { name: "Enabled" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Sales" }));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    expect(onSubmit).toHaveReturnedWith({ enabled: true, roles: ["r1", "r2"] });
  });
});
