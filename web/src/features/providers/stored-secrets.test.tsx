// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import { StoredSecrets } from "./stored-secrets";

const MASK = "sk-m************89";

function show() {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <StoredSecrets addresses={{ base_url: "https://a.example" }} secrets={{ api_key: MASK }}>
        <input aria-label="url" name="base_url" defaultValue="https://a.example" />
        <input aria-label="key" name="api_key" defaultValue={MASK} />
        <input aria-label="name" name="label" defaultValue="A" />
      </StoredSecrets>
    </I18nextProvider>,
  );
  return {
    url: screen.getByLabelText<HTMLInputElement>("url"),
    key: screen.getByLabelText<HTMLInputElement>("key"),
    name: screen.getByLabelText<HTMLInputElement>("name"),
  };
}

afterEach(cleanup);

const type = (input: HTMLInputElement, value: string) =>
  fireEvent.input(input, { target: { value } });

describe("StoredSecrets", () => {
  it("empties the masked secret while the address is another one", () => {
    const { url, key } = show();

    type(url, "https://b.example");
    expect(key.value).toBe("");
    expect(screen.getByRole("status")).toBeTruthy();

    type(url, "https://a.example");
    expect(key.value).toBe(MASK);
    expect(screen.queryByRole("status")).toBeNull();
  });

  it("keeps a secret that was typed, and ignores other fields", () => {
    const { url, key, name } = show();

    type(name, "B");
    expect(key.value).toBe(MASK);

    type(key, "sk-new");
    type(url, "https://b.example");
    expect(key.value).toBe("sk-new");
    expect(screen.queryByRole("status")).toBeNull();
  });
});
