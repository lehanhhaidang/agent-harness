// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import type { PendingFileResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { UploadStep } from "./upload-step";

type Upload = { name: string; finish: () => void; fail: () => void };
const server = vi.hoisted(() => ({ uploads: [] as Upload[] }));

vi.mock("../knowledge-queries", () => ({
  useUploadLimits: () => ({ data: undefined }),
  useDiscardKnowledgeFile: () => ({ mutate: () => {} }),
  useUploadKnowledgeFile: () => ({
    mutateAsync: ({ body }: { body: { file: File } }) =>
      new Promise((resolve, reject) => {
        const { name } = body.file;
        server.uploads.push({
          name,
          finish: () => resolve({ id: name, name, size_bytes: 1 }),
          fail: () => reject(new Error("refused")),
        });
      }),
  }),
}));

beforeEach(() => {
  server.uploads = [];
});
afterEach(cleanup);

function Wizard() {
  const [files, setFiles] = useState<PendingFileResponse[]>([]);
  return <UploadStep files={files} onFilesChange={setFiles} onNext={() => {}} />;
}

function setup() {
  const { container } = render(
    <I18nextProvider i18n={createI18n("en")}>
      <Wizard />
    </I18nextProvider>,
  );
  const input = container.querySelector<HTMLInputElement>('input[type="file"]')!;
  return (...names: string[]) =>
    fireEvent.change(input, { target: { files: names.map((name) => new File(["x"], name)) } });
}

const settle = (name: string, how: "finish" | "fail") =>
  act(async () => server.uploads.find((upload) => upload.name === name)![how]());
const listed = () => screen.queryAllByRole("listitem").map((item) => item.textContent);
const button = () => screen.getAllByRole<HTMLButtonElement>("button").at(-1)!;

it("keeps every file when more are added while others still upload", async () => {
  const add = setup();
  add("a.md", "b.md");
  add("c.md");

  await settle("c.md", "finish");
  expect(button().disabled).toBe(true);
  await settle("a.md", "finish");
  await settle("b.md", "finish");

  expect(listed()).toEqual([
    expect.stringContaining("c.md"),
    expect.stringContaining("a.md"),
    expect.stringContaining("b.md"),
  ]);
  expect(button().disabled).toBe(false);
});

it("keeps the reason a file failed when another batch succeeds", async () => {
  const add = setup();
  add("bad.md");
  add("good.md");

  await settle("bad.md", "fail");
  await settle("good.md", "finish");

  expect(screen.getByText(/bad\.md/)).not.toBeNull();
  expect(listed()).toHaveLength(1);
});
