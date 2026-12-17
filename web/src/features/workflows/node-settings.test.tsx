// @vitest-environment jsdom
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, fireEvent, render, screen } from "@testing-library/react";
import { useState } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it } from "vitest";

import { createI18n } from "@/shared/i18n";

import type { GraphNode } from "./graph";
import { NodeSettings } from "./node-settings";

afterEach(cleanup);

function ToolSettingsHarness({
  initialArguments = {},
  onSettings,
}: {
  initialArguments?: Record<string, string>;
  onSettings?: (settings: Record<string, unknown>) => void;
}) {
  const [settings, setSettings] = useState<Record<string, unknown>>({
    tool: "crm__create_ticket",
    arguments: initialArguments,
    mode: "allow",
  });
  const node: GraphNode = {
    key: "tool",
    type: "tool",
    title: "",
    position: { x: 0, y: 0 },
    settings,
  };
  return (
    <NodeSettings
      node={node}
      settings={settings}
      variables={["start.inputs.query"]}
      issueOf={(setting) => ({ setting, message: null })}
      onChange={(next) => {
        setSettings(next);
        onSettings?.(next);
      }}
    />
  );
}

function show(
  initialArguments: Record<string, string> = {},
  onSettings?: (settings: Record<string, unknown>) => void,
) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false, enabled: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <I18nextProvider i18n={createI18n("en")}>
        <ToolSettingsHarness initialArguments={initialArguments} onSettings={onSettings} />
      </I18nextProvider>
    </QueryClientProvider>,
  );
}

function focusEditorAtEnd(editor: HTMLElement) {
  editor.focus();
  const selection = window.getSelection();
  const range = document.createRange();
  range.selectNodeContents(editor);
  range.collapse(false);
  selection?.removeAllRanges();
  selection?.addRange(range);
  document.dispatchEvent(new Event("selectionchange"));
}

async function flushLexical() {
  await act(async () => {
    await Promise.resolve();
  });
}

describe("ToolSettings arguments", () => {
  it("keeps focus in the second argument when the first argument's value editor has text and selection", async () => {
    let latest: Record<string, unknown> = {};
    show({ id: "123" }, (next) => {
      latest = next;
    });

    const firstEditor = document.querySelector<HTMLElement>('[contenteditable="true"]');
    expect(firstEditor?.textContent).toBe("123");
    await act(async () => {
      focusEditorAtEnd(firstEditor!);
    });
    await flushLexical();

    fireEvent.click(screen.getByRole("button", { name: "Add" }));
    await flushLexical();

    const argInputs = screen.getAllByPlaceholderText("Argument");
    expect(argInputs).toHaveLength(2);
    const secondName = argInputs[1]!;
    secondName.focus();
    expect(document.activeElement).toBe(secondName);

    // Typing a prefix that temporarily collides with the first argument ("id" -> "id_2")
    // must keep both rows intact and must not pull focus back to the first editor.
    for (const next of ["i", "id", "id_", "id_2"]) {
      fireEvent.change(secondName, { target: { value: next } });
      await flushLexical();
      expect(screen.getAllByPlaceholderText("Argument")).toHaveLength(2);
      expect(document.activeElement).toBe(secondName);
    }

    expect(latest.arguments).toEqual({ id: "123", id_2: "" });
  });

  it("keeps the second argument's displayed value after deleting the first argument", async () => {
    let latest: Record<string, unknown> = {};
    show({ first: "alpha", second: "beta" }, (next) => {
      latest = next;
    });

    const removeButtons = screen.getAllByRole("button", { name: "Remove" });
    expect(removeButtons).toHaveLength(2);

    fireEvent.click(removeButtons[0]!);
    await flushLexical();

    const argInputs = screen.getAllByPlaceholderText("Argument") as HTMLInputElement[];
    expect(argInputs).toHaveLength(1);
    expect(argInputs[0]?.value).toBe("second");

    const editors = document.querySelectorAll<HTMLElement>('[contenteditable="true"]');
    expect(editors).toHaveLength(1);
    expect(editors[0]?.textContent).toBe("beta");
    expect(latest.arguments).toEqual({ second: "beta" });
  });

  it("allows adding multiple blank argument rows before naming them", () => {
    show();

    const add = screen.getByRole("button", { name: "Add" });
    fireEvent.click(add);
    fireEvent.click(add);

    expect(screen.getAllByPlaceholderText("Argument")).toHaveLength(2);
  });
});
