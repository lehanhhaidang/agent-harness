// @vitest-environment jsdom
import { cleanup, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { RetrievalTestPage } from "./retrieval-test-page";

vi.mock("./knowledge-queries", () => {
  const chunk = {
    document_id: "doc",
    document_name: "contract.pdf",
    position: 1,
    page: 7,
    from_graph: false,
    score: 0.9,
    vector_score: null,
    keyword_score: 0.9,
  };
  const child = { segment_id: "child", content: "eight percent", score: 0.9 };
  return {
    useKnowledgeBase: () => ({ data: { external: null, property_fields: [] } }),
    useRerankProviders: () => ({ data: [] }),
    useRetrievalTest: () => ({
      mutate: () => {},
      isPending: false,
      isError: false,
      data: {
        method: "full_text",
        warnings: [],
        relations: [],
        chunks: [
          {
            ...chunk,
            segment_id: "a",
            content: "The penalty is eight percent.",
            heading: "Chapter 2 > Article 7",
            children: [{ ...child, heading: "Chapter 2 > Article 7" }],
          },
          {
            ...chunk,
            segment_id: "b",
            content: "The whole document.",
            heading: "",
            children: [{ ...child, heading: "Article 8" }],
          },
        ],
      },
    }),
  };
});

afterEach(cleanup);

it("names the section above a result, and above a match only when it differs", () => {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <RetrievalTestPage kbId="kb" />
    </I18nextProvider>,
  );

  expect(screen.getAllByText("Chapter 2 > Article 7")).toHaveLength(1);
  expect(screen.getAllByText("Article 8")).toHaveLength(1);
});
