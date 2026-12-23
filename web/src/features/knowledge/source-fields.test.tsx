// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { EmbeddingFields } from "./source-fields";

vi.mock("./knowledge-queries", () => ({
  useEmbeddingProviders: () => ({
    isError: false,
    data: [
      {
        name: "openai",
        label: "OpenAI",
        configured: true,
        models: [],
        suggested_models: ["text-embedding-3-small"],
      },
    ],
  }),
}));

afterEach(cleanup);

function show(provider: string | null, model: string | null) {
  return render(
    <I18nextProvider i18n={createI18n("en")}>
      <EmbeddingFields provider={provider} model={model} />
    </I18nextProvider>,
  );
}

it("says what keywords only cannot find", () => {
  show(null, null);
  expect(screen.getByText(/another language/)).not.toBeNull();
});

it("submits the given model and shows no note", () => {
  const { container } = show("openai", "text-embedding-3-small");
  expect(container.querySelector<HTMLInputElement>('[name="model"]')!.value).toBe(
    "text-embedding-3-small",
  );
  expect(screen.queryByText(/another language/)).toBeNull();
});
