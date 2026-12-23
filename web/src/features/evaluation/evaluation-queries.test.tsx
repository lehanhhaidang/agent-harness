// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, expect, it, vi } from "vitest";

import { client } from "@/shared/api/generated/client.gen";

import { useUploadQuestionSet } from "./evaluation-queries";

afterEach(cleanup);

function wrapper({ children }: { children: ReactNode }) {
  return <QueryClientProvider client={new QueryClient()}>{children}</QueryClientProvider>;
}

it("sends the chosen file to the API", async () => {
  const send = vi.fn<typeof fetch>(async () =>
    Response.json({ code: "invalid_question_file", message: "x" }, { status: 422 }),
  );
  client.setConfig({ baseUrl: "http://localhost", fetch: send });
  const { result } = renderHook(() => useUploadQuestionSet(), { wrapper });

  await act(async () => {
    const file = new File(["question\nWho?"], "questions.csv", { type: "text/csv" });
    await result.current.mutateAsync({ body: { file, name: "Mine" } }).catch(() => undefined);
  });

  expect(send).toHaveBeenCalledOnce();
});
