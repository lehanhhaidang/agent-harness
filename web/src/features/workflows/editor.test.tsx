// @vitest-environment jsdom
import { act, cleanup, fireEvent, render, renderHook, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";
import type { WorkflowResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { insertStep } from "./insertion";
import { Payload } from "./payload";
import { NodePicker } from "./node-picker";
import { type Graph, fromFlow, toFlow } from "./graph";
import { outdated } from "./canvas-run";
import { useAutosave } from "./use-autosave";
import { PathSetting, SourceSetting } from "./path-fields";
import { droppedPath } from "./paths";

const save = vi.hoisted(() => ({
  mutateAsync:
    vi.fn<
      (variables: {
        body: { expected_draft_updated_at: string; graph: Graph };
      }) => Promise<{ updated_at: string; problems: never[] }>
    >(),
  isPending: false,
  isError: false,
  error: {} as unknown,
  reset: vi.fn<() => void>(),
}));
vi.mock("./workflow-queries", () => ({ useSaveWorkflowDraft: () => save }));
afterEach(() => {
  cleanup();
  vi.useRealTimers();
  vi.restoreAllMocks();
  save.isPending = false;
  save.isError = false;
  save.mutateAsync.mockReset();
});

const graph: Graph = {
  version: 1,
  nodes: ["start", "merge", "end"].map((key, i) => ({
    key,
    version: 1,
    type: key as "start" | "merge" | "end",
    title: key,
    settings: {},
    position: { x: i * 200, y: 0 },
  })),
  edges: [
    ...["a", "b"].map((target_port) => ({
      source: "start",
      target: "merge",
      handle: "out",
      target_port,
    })),
    { source: "merge", target: "end", handle: "out" },
  ],
};

it("retains both input handles and only invalidates affected results", () => {
  const flow = toFlow(graph);
  expect(new Set(flow.edges.map((e) => e.id)).size).toBe(3);
  const current = fromFlow(flow.nodes, flow.edges);
  expect(current).toEqual(graph);
  current.nodes[0]!.title = "Renamed";
  expect(outdated(current, graph).size).toBe(0);
  current.nodes[1]!.settings = { join: "left" };
  expect([...outdated(current, graph)]).toEqual(["merge", "end"]);
});

it("keeps numeric row indices and literal dots on a drag", () => {
  const binding = { node_key: "start", port: "out", path: ["rows", 0, "a.b"], kind: "number" };
  expect(droppedPath(JSON.stringify(binding))).toEqual(binding);
  expect(droppedPath("not JSON")).toBeNull();
});

it("selects by alias from a thousand catalog entries with the keyboard", () => {
  const catalog = Array.from({ length: 1000 }, (_, i) => ({
    type: i === 999 ? "filter" : "kind" + i,
    aliases: i === 999 ? ["where"] : [],
    version: 1,
    group: "data",
  })) as WorkflowResponse["catalog"];
  const pick = vi.fn<(kind: string) => void>();
  const close = vi.fn<() => void>();
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <NodePicker
        catalog={catalog}
        onPick={pick}
        close={close}
        recent={[]}
        favorites={[]}
        toggle={vi.fn<(kind: string) => void>()}
      />
    </I18nextProvider>,
  );
  const input = screen.getByRole("textbox");
  expect(screen.getAllByRole("button").length).toBeLessThan(100);
  fireEvent.change(input, { target: { value: "where" } });
  fireEvent.keyDown(input, { key: "ArrowDown" });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(pick).toHaveBeenCalledWith("filter");
  fireEvent.keyDown(input, { key: "Escape" });
  expect(close).toHaveBeenCalledOnce();
});

it("offers ready-made requests, also from the keyboard", () => {
  const preset = vi.fn<(preset: { id: string }) => void>();
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <NodePicker
        catalog={[]}
        onPick={vi.fn<(kind: string) => void>()}
        close={vi.fn<() => void>()}
        recent={[]}
        favorites={[]}
        toggle={vi.fn<(kind: string) => void>()}
        onPreset={preset}
      />
    </I18nextProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: /Binance: price candles/ }));
  expect(preset.mock.lastCall?.[0].id).toBe("binance_candles");

  const input = screen.getByRole("textbox");
  fireEvent.change(input, { target: { value: "ohlc" } });
  fireEvent.keyDown(input, { key: "Enter" });
  expect(preset.mock.lastCall?.[0].id).toBe("binance_candles");
});

it("queues the next snapshot against the acknowledged revision and blocks conflicts", async () => {
  vi.useFakeTimers();
  const sent = Promise.withResolvers<{ updated_at: string; problems: never[] }>();
  save.mutateAsync.mockReturnValueOnce(sent.promise);
  save.mutateAsync.mockResolvedValue({ updated_at: "r3", problems: [] });
  const { result, rerender } = renderHook((draft) => useAutosave("id", draft, "r1"), {
    initialProps: graph,
  });
  const first = { ...graph, notes: [{ x: 0, y: 0, text: "first" }] };
  rerender(first);
  expect(result.current.status).toBe("saving");
  act(() => vi.advanceTimersByTime(700));
  expect(save.mutateAsync.mock.calls[0]![0].body.expected_draft_updated_at).toBe("r1");
  save.isPending = true;
  const second = { ...graph, notes: [{ x: 0, y: 0, text: "second" }] };
  rerender(second);
  act(() => vi.advanceTimersByTime(1000));
  expect(save.mutateAsync).toHaveBeenCalledOnce();
  save.isPending = false;
  await act(async () => {
    sent.resolve({ updated_at: "r2", problems: [] });
    await sent.promise;
  });
  await act(async () => vi.advanceTimersByTime(700));
  expect(save.mutateAsync.mock.calls[1]![0].body).toEqual({
    expected_draft_updated_at: "r2",
    graph: second,
  });
  save.isError = true;
  save.error = { code: "draft_conflict" };
  rerender(second);
  expect(result.current.status).toBe("conflict");
  act(() => vi.advanceTimersByTime(2000));
  expect(save.mutateAsync).toHaveBeenCalledTimes(2);
});

it("saves an edit still waiting when the editor closes, after the save already on its way", async () => {
  vi.useFakeTimers();
  const sent = Promise.withResolvers<{ updated_at: string; problems: never[] }>();
  save.mutateAsync.mockReturnValueOnce(sent.promise);
  save.mutateAsync.mockResolvedValue({ updated_at: "r3", problems: [] });
  const { rerender, unmount } = renderHook((draft) => useAutosave("id", draft, "r1"), {
    initialProps: graph,
  });
  rerender({ ...graph, notes: [{ x: 0, y: 0, text: "first" }] });
  act(() => vi.advanceTimersByTime(700));
  const second = { ...graph, notes: [{ x: 0, y: 0, text: "second" }] };
  rerender(second);
  unmount();
  expect(save.mutateAsync).toHaveBeenCalledOnce();
  await act(async () => sent.resolve({ updated_at: "r2", problems: [] }));
  expect(save.mutateAsync.mock.calls[1]![0].body).toEqual({
    expected_draft_updated_at: "r2",
    graph: second,
  });
});

it("saves nothing more when the editor closes with everything saved", () => {
  const { unmount } = renderHook(() => useAutosave("id", graph, "r1"));
  unmount();
  expect(save.mutateAsync).not.toHaveBeenCalled();
});

it("inserts without redirecting data, optionally reconnects and can undo both changes", () => {
  const edge = { source: "fetch", handle: "out", target: "sort" };
  const before: Graph = {
    nodes: [
      { ...graph.nodes[0]!, type: "http_request", key: "fetch" },
      {
        ...graph.nodes[1]!,
        type: "sort",
        key: "sort",
        settings: { source: { node_key: "fetch", port: "out", path: ["items"] } },
      },
    ],
    edges: [edge],
  };
  const snapshot = structuredClone(before);
  const result = insertStep(before, edge, {
    ...graph.nodes[1]!,
    type: "filter",
    key: "keep",
    definition: { collection_fields: ["items"] } as Graph["nodes"][number]["definition"],
  });
  expect(result?.after.edges).toEqual([
    { ...edge, target: "keep" },
    { ...edge, source: "keep" },
  ]);
  expect(result?.after.nodes[1]?.settings.source).toEqual({
    node_key: "fetch",
    port: "out",
    path: ["items"],
  });
  expect(result?.redirect?.nodes[1]?.settings.source).toEqual({
    node_key: "keep",
    port: "out",
    path: ["items"],
  });
  expect(result?.before).toEqual(snapshot);
  expect(insertStep(before, edge, graph.nodes[2]!)).toBeNull();
  expect(before).toEqual(snapshot);
});

it("keeps the selected item across views, including typed keys on the second page", () => {
  const bind = vi.fn<(value: unknown) => void>(),
    update = vi.fn<(value: unknown) => void>();
  const items = Array.from({ length: 56 }, (_, i) => ({
    id: "row-" + i,
    json: { "a.b": i },
    sources: [],
  }));
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <Payload value={{ items }} source="fetch" port="out" />
      <SourceSetting
        settings={{}}
        variables={[]}
        issueOf={(setting) => ({ setting, message: null })}
        onChange={bind}
      />
      <PathSetting label="Number" kind="number" path={[]} onChange={update} />
      <PathSetting label="Text" kind="string" path={[]} onChange={update} />
    </I18nextProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Table" }));
  fireEvent.click(screen.getAllByRole("button", { name: "Next" }).at(-1)!);
  fireEvent.click(screen.getAllByRole("button", { name: "54" })[0]!);
  fireEvent.click(screen.getByRole("button", { name: "JSON" }));
  expect(screen.getByText(/"a.b": 53/)).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "Schema" }));
  const transfer = new Map<string, string>();
  fireEvent.dragStart(screen.getByText("a.b"), {
    dataTransfer: { setData: (k: string, v: string) => transfer.set(k, v) },
  });
  const source = screen.getByLabelText("Input list");
  const number = screen.getByLabelText("Number");
  const string = screen.getByLabelText("Text");
  const drop = { dataTransfer: { getData: (key: string) => transfer.get(key) } };
  fireEvent.drop(source, drop);
  expect(bind).toHaveBeenCalledWith({
    source: { node_key: "fetch", port: "out", path: ["items", 53, "json", "a.b"] },
  });
  fireEvent.drop(number, drop);
  expect(update).toHaveBeenCalledWith(["a.b"]);
  fireEvent.drop(string, drop);
  expect(update).toHaveBeenCalledTimes(1);
  expect(string.getAttribute("aria-invalid")).toBe("true");
  expect(droppedPath(transfer.get("application/x-workflow-binding")!)?.path).toEqual([
    "items",
    53,
    "json",
    "a.b",
  ]);
});

it("requires a successful retry before the editor is ready to run", async () => {
  vi.useFakeTimers();
  save.mutateAsync.mockRejectedValueOnce(new Error("offline"));
  const { result, rerender } = renderHook((draft) => useAutosave("wf", draft, "r1"), {
    initialProps: graph,
  });
  const edited = { ...graph, notes: [{ x: 1, y: 2, text: "changed" }] };
  rerender(edited);
  await act(async () => vi.advanceTimersByTime(700));
  save.isError = true;
  save.error = new Error("offline");
  rerender(edited);
  expect(result.current.status).toBe("error");
  act(() => vi.advanceTimersByTime(2000));
  expect(save.mutateAsync).toHaveBeenCalledOnce();
  act(() => result.current.retry());
  save.isError = false;
  rerender(edited);
  expect(result.current.status).toBe("saving");
  save.mutateAsync.mockResolvedValueOnce({ updated_at: "r2", problems: [] });
  await act(async () => vi.advanceTimersByTime(700));
  expect(result.current.status).toBe("saved");
  expect(result.current.revision).toBe("r2");
});
