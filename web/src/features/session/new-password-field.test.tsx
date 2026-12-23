// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import { NewPasswordField } from "./new-password-field";

afterEach(cleanup);

it.each([
  ["", 0, false],
  ["matkhau", 1, false],
  ["matkhau1", 3, false],
  ["MATKHAU1", 3, false],
  ["Matkhauu", 3, false],
  ["Matkhau1", 4, true],
])("ticks the rules that %j meets", (password, met, valid) => {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <NewPasswordField label="Password" />
    </I18nextProvider>,
  );
  const input = screen.getByLabelText<HTMLInputElement>("Password");
  if (password) fireEvent.change(input, { target: { value: password } });
  expect(screen.queryAllByText("(met)")).toHaveLength(met);
  expect(input.checkValidity()).toBe(valid);
});
