// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { DocumentResponse, KnowledgeBaseResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { TooltipProvider } from "@/shared/ui";

import { DocumentPropertiesDialog } from "./document-properties-dialog";
import { PropertyFieldsPanel } from "./property-fields-panel";

const requests = vi.hoisted(() => ({ bodies: [] as unknown[], error: null as unknown }));

vi.mock("../knowledge-queries", () => {
  const mutation = () => ({
    mutate: ({ body }: { body: unknown }, { onSuccess }: { onSuccess: () => void }) => {
      requests.bodies.push(body);
      onSuccess();
    },
    reset: () => {},
    isPending: false,
    isError: requests.error !== null,
    error: requests.error,
  });
  return { useSetPropertyFields: mutation, useSetDocumentProperties: mutation };
});

const kb = {
  id: "kb",
  name: "Policies",
  property_fields: [
    { name: "status", type: "text" },
    { name: "price", type: "number" },
  ],
} as KnowledgeBaseResponse;

function document(id: string, properties: DocumentResponse["properties"]): DocumentResponse {
  return { id, name: `${id}.pdf`, properties } as DocumentResponse;
}

function show(children: ReactNode) {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <TooltipProvider>{children}</TooltipProvider>
    </I18nextProvider>,
  );
}

beforeEach(() => {
  requests.bodies = [];
  requests.error = null;
});
afterEach(cleanup);

it("sends every field of one document, a blank one as removed", async () => {
  show(<DocumentPropertiesDialog kb={kb} documents={[document("a", { status: "x", price: 5 })]} />);
  fireEvent.click(screen.getByRole("button", { name: "Properties" }));

  fireEvent.change(await screen.findByLabelText("status"), { target: { value: " " } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(() =>
    expect(requests.bodies).toEqual([{ document_ids: ["a"], values: { status: null, price: 5 } }]),
  );
});

it("sends only the filled fields of several documents", async () => {
  const documents = [document("a", { status: "x" }), document("b", {})];
  show(<DocumentPropertiesDialog kb={kb} documents={documents} />);
  fireEvent.click(screen.getByRole("button", { name: "Edit properties of 2 documents" }));

  fireEvent.change(await screen.findByLabelText("price"), { target: { value: "7" } });
  fireEvent.click(screen.getByRole("button", { name: "Save" }));

  await waitFor(() =>
    expect(requests.bodies).toEqual([{ document_ids: ["a", "b"], values: { price: 7 } }]),
  );
});

it("warns that removing a field deletes its values, then saves the others", () => {
  show(<PropertyFieldsPanel kb={kb} />);
  expect(screen.queryByRole("button", { name: "Save" })).toBeNull();

  fireEvent.click(screen.getByRole("button", { name: "Remove field status" }));

  expect(screen.getByText(/deletes the documents' values of: status/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Save" }));
  expect(requests.bodies).toEqual([{ fields: [{ name: "price", type: "number" }] }]);
});

it("names the agents that keep a field from being removed", () => {
  requests.error = {
    code: "property_field_in_use",
    message: "x",
    field: "status",
    used_by: ["Ann", "Zoe"],
  };

  show(<PropertyFieldsPanel kb={kb} />);

  expect(screen.getByRole("alert").textContent).toContain("Ann, Zoe");
});
