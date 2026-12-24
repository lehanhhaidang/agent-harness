// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it } from "vitest";

import type { RetrievedSource } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { ChatMarkdown } from "./chat-markdown";
import type { ToolLine } from "./chat-reducer";
import { withoutCitations } from "./citations";
import { MessageSources } from "./message-sources";
import { ToolActivity } from "./tool-activity";

afterEach(cleanup);

function show(node: React.ReactNode) {
  return render(<I18nextProvider i18n={createI18n("en")}>{node}</I18nextProvider>);
}

function source(position: number, name: string): RetrievedSource {
  return {
    position,
    knowledge_base_id: "00000000-0000-0000-0000-000000000001",
    document_id: `00000000-0000-0000-0000-00000000000${name.length}`,
    document_name: name,
    segment_id: `00000000-0000-0000-0000-0000000000${position + 10}`,
    page: 3,
    score: 0.9,
    excerpt: `Excerpt ${position}`,
  };
}

describe("Citations", () => {
  it("can be removed from an answer, outside code and for known sources only", () => {
    const text = "Leave is 12 days [1][2]. Not [7], `rows[1]`.\n```\nrows[2]\n```\nDone [2].";
    expect(withoutCitations(text, [source(1, "a.pdf"), source(2, "b.pdf")])).toBe(
      "Leave is 12 days. Not [7], `rows[1]`.\n```\nrows[2]\n```\nDone.",
    );
  });

  it("turns the numbers of known sources into buttons, outside code and links", () => {
    const text = "Leave is **12 days [1]**. Not [7], `rows[1]`, [see [1]](https://example.com).";
    show(<ChatMarkdown content={text} sources={[source(1, "a.pdf")]} />);

    expect(screen.getAllByRole("button")).toHaveLength(1);
    expect(screen.getByText("rows[1]")).toBeTruthy();
    expect(document.body.textContent).toContain("Not [7]");
  });

  it("shows the excerpt behind a number", async () => {
    show(<ChatMarkdown content="Leave is 12 days [1]." sources={[source(1, "a.pdf")]} />);

    fireEvent.click(screen.getByRole("button", { name: "Source 1: a.pdf" }));

    expect(await screen.findByText("Excerpt 1")).toBeTruthy();
  });

  it("folds the documents into one line", () => {
    show(
      <MessageSources sources={[source(1, "a.pdf"), source(2, "a.pdf"), source(3, "bb.pdf")]} />,
    );

    expect(screen.getByText("2 sources")).toBeTruthy();
    expect(document.querySelector("details")?.open).toBe(false);
  });
});

describe("Tool activity", () => {
  const line = (
    id: string,
    tool: string,
    status: ToolLine["status"],
    label?: string,
  ): ToolLine => ({
    id,
    tool,
    status,
    label: label ?? null,
    at: 0,
  });

  it("shows only the call that runs now", () => {
    show(
      <ToolActivity
        lines={[
          line("1", "search_knowledge", "succeeded"),
          line("2", "crm__find", "running", "CRM"),
        ]}
      />,
    );

    expect(document.body.textContent).toBe("Using CRM…");
  });

  it("shows repeated calls once and folds different ones", () => {
    const again = [
      line("1", "search_knowledge", "succeeded"),
      line("2", "search_knowledge", "succeeded"),
    ];
    const { unmount } = show(<ToolActivity lines={again} />);
    expect(document.body.textContent).toBe("Searched the documents");
    unmount();

    show(<ToolActivity lines={[...again, line("3", "crm__find", "succeeded", "CRM")]} />);
    expect(screen.getByText("3 steps")).toBeTruthy();
    expect(screen.getByText("Used CRM")).toBeTruthy();
  });
});
