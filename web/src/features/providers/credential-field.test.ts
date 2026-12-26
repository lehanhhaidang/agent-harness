import { describe, expect, it } from "vitest";

import type { FormFieldResponse } from "@/shared/api";

import { readCredentialValues } from "./credential-field";

function field(name: string, type: string): FormFieldResponse {
  return {
    name,
    type,
    label: name,
    required: false,
    default: null,
    help: null,
    placeholder: null,
    options: [],
    is_address: false,
  };
}

describe("readCredentialValues", () => {
  const schema = [field("api_key", "secret"), field("base_url", "text"), field("beta", "boolean")];

  it("keeps filled fields, drops blank ones, and reads checkboxes as true or false", () => {
    const form = new FormData();
    form.set("api_key", "sk-****abcd");
    form.set("base_url", "  ");

    expect(readCredentialValues(form, schema)).toEqual({ api_key: "sk-****abcd", beta: "false" });
  });

  it("ignores values the schema does not declare", () => {
    const form = new FormData();
    form.set("api_key", "sk-1");
    form.set("beta", "on");
    form.set("extra", "x");

    expect(readCredentialValues(form, schema)).toEqual({ api_key: "sk-1", beta: "true" });
  });
});
