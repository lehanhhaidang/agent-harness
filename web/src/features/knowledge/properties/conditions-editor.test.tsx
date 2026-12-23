// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it } from "vitest";

import type { PropertyFieldBody } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { TooltipProvider } from "@/shared/ui";

import { ConditionsEditor } from "./conditions-editor";
import { type ConditionDraft, toConditions } from "./property-values";

const FIELDS: PropertyFieldBody[] = [{ name: "effective_to", type: "date" }];

function Editor() {
  const [drafts, setDrafts] = useState<ConditionDraft[]>([]);
  return (
    <>
      <ConditionsEditor fields={FIELDS} drafts={drafts} onChange={setDrafts} />
      <output>{JSON.stringify(toConditions(drafts, FIELDS))}</output>
    </>
  );
}

afterEach(cleanup);

it("adds a date condition on today, takes a fixed date instead, and removes it", () => {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <TooltipProvider>
        <Editor />
      </TooltipProvider>
    </I18nextProvider>,
  );
  const conditions = () => JSON.parse(screen.getByRole("status").textContent ?? "") as unknown;

  fireEvent.click(screen.getByRole("button", { name: "Add condition" }));
  fireEvent.click(screen.getByRole("checkbox", { name: "Also accept documents without a value" }));
  const condition = { field: "effective_to", operator: "is", or_empty: true };
  expect(conditions()).toEqual([{ ...condition, value: "today" }]);

  fireEvent.click(screen.getByRole("checkbox", { name: "The day of the search (UTC)" }));
  fireEvent.change(screen.getByLabelText("Value"), { target: { value: "2027-01-01" } });
  expect(conditions()).toEqual([{ ...condition, value: "2027-01-01" }]);

  fireEvent.click(screen.getByRole("button", { name: "Remove condition" }));
  expect(conditions()).toEqual([]);
});
