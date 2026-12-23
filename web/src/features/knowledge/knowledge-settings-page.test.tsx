// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { KnowledgeBaseBody } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { KnowledgeSettingsPage } from "./knowledge-settings-page";

type Saved = { body: KnowledgeBaseBody };

const saved = vi.hoisted(() => ({ bodies: [] as unknown[] }));

vi.mock("next/navigation", () => ({ useRouter: () => ({ push: () => {} }) }));
vi.mock("./knowledge-graph-panel", () => ({ KnowledgeGraphPanel: () => null }));
vi.mock("./knowledge-queries", () => {
  const idle = () => ({ mutate: () => {}, reset: () => {}, isPending: false, isError: false });
  const empty = () => ({ data: [], isError: false });
  return {
    useKnowledgeBase: () => ({
      isError: false,
      data: {
        id: "kb",
        name: "Base",
        description: "",
        external: null,
        document_count: 3,
        property_fields: [],
        chunking: { mode: "general", max_chars: 500, overlap_chars: 50 },
        reader: "builtin",
        reader_fallback: false,
        embedding: { provider: null, model: null },
      },
    }),
    useUpdateKnowledgeBase: () => ({
      ...idle(),
      mutate: ({ body }: Saved, { onSuccess }: { onSuccess: () => void }) => {
        saved.bodies.push(body);
        onSuccess();
      },
    }),
    useDeleteKnowledgeBase: idle,
    useSetPropertyFields: idle,
    useCancelDocument: idle,
    useIndexingDocuments: empty,
    useReaderStatuses: () => ({ data: undefined }),
    useEmbeddingProviders: empty,
  };
});

afterEach(cleanup);

it("keeps the unsaved indexing bar after the name saves on its own", async () => {
  const { container } = render(
    <I18nextProvider i18n={createI18n("en")}>
      <KnowledgeSettingsPage kbId="kb" />
    </I18nextProvider>,
  );
  const field = (name: string) => container.querySelector<HTMLInputElement>(`[name="${name}"]`)!;

  fireEvent.input(field("max_chars"), { target: { value: "900" } });
  await waitFor(() => expect(screen.queryByRole("region")).not.toBeNull());

  fireEvent.input(field("name"), { target: { value: "Renamed" } });
  fireEvent.blur(field("name"));

  expect(saved.bodies).toMatchObject([{ name: "Renamed", chunking: { max_chars: 500 } }]);
  expect(field("max_chars").value).toBe("900");
  expect(screen.queryByRole("region")).not.toBeNull();
});
