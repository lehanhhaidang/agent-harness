import { describe, expect, it } from "vitest";

import { formChecked, formLines, formOptionalText, formText } from "./form-values";

function form(entries: Record<string, string>): FormData {
  const data = new FormData();
  for (const [name, value] of Object.entries(entries)) data.set(name, value);
  return data;
}

describe("form values", () => {
  it("reads text and treats missing fields as empty", () => {
    expect(formText(form({ name: "Bot" }), "name")).toBe("Bot");
    expect(formText(form({}), "name")).toBe("");
  });

  it("turns blank optional fields into null", () => {
    expect(formOptionalText(form({ issuer: "  " }), "issuer")).toBeNull();
    expect(formOptionalText(form({ issuer: " https://id " }), "issuer")).toBe("https://id");
  });

  it("splits lines and drops blank ones", () => {
    expect(formLines(form({ origins: "https://a\n\n  https://b  \n" }), "origins")).toEqual([
      "https://a",
      "https://b",
    ]);
  });

  it("reports checkboxes", () => {
    expect(formChecked(form({ anonymous: "on" }), "anonymous")).toBe(true);
    expect(formChecked(form({}), "anonymous")).toBe(false);
  });
});
