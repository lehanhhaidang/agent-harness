// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { KnowledgeBaseResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { UploadDocumentsDialog } from "./upload-documents-dialog";

vi.mock("../knowledge-config-strip", () => ({ KnowledgeConfigStrip: () => null }));
vi.mock("../knowledge-queries", () => ({
  useUploadDocument: () => ({ mutateAsync: () => Promise.resolve() }),
  useUploadLimits: () => ({ data: undefined }),
}));

afterEach(cleanup);

it("keeps every file when they are picked in several rounds", async () => {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <UploadDocumentsDialog kb={{ id: "kb" } as KnowledgeBaseResponse} />
    </I18nextProvider>,
  );
  fireEvent.click(screen.getByRole("button"));
  await screen.findByRole("dialog");
  const input = document.querySelector<HTMLInputElement>('input[type="file"]')!;
  // Browsers empty the same FileList when the input is cleared; jsdom does not.
  const live: File[] = [];
  Object.defineProperty(input, "files", { get: () => live });
  Object.defineProperty(input, "value", {
    get: () => "",
    set: () => {
      live.length = 0;
    },
  });

  const names = ["a.txt", "b.txt", "c.txt", "d.txt"];
  for (const name of names) {
    live.push(new File(["x"], name));
    fireEvent.change(input);
  }

  for (const name of names) expect(screen.queryByText(name)).not.toBeNull();
});
