// @vitest-environment jsdom
import { fireEvent, render, screen } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { beforeEach, expect, it, vi } from "vitest";

import { createI18n } from "@/shared/i18n";

import { EventStreamSettings, EventStreamState } from "./event-stream";
import type { SettingsProps } from "./node-settings";

const { listener } = vi.hoisted(() => ({ listener: vi.fn<() => unknown>() }));
vi.mock("./workflow-queries", () => ({ useWorkflowListener: listener }));
vi.mock("./http-settings", () => ({ CredentialSetting: () => null }));

const change = vi.fn<(settings: Record<string, unknown>) => void>();
beforeEach(() => vi.clearAllMocks());

function form(settings: Record<string, unknown>) {
  const props = {
    settings,
    issueOf: () => undefined,
    onChange: change,
  } as unknown as SettingsProps;
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <EventStreamSettings {...props} />
    </I18nextProvider>,
  );
}

function state(data: Record<string, unknown>) {
  listener.mockReturnValue({ data });
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <EventStreamState workflowId="w" />
    </I18nextProvider>,
  );
}

it("turns on with an address to fill in", () => {
  form({ webhook: true });
  fireEvent.click(screen.getByRole("checkbox"));
  expect(change).toHaveBeenCalledWith({ webhook: true, sse: { url: "" } });
});

it("keeps the credential when the address changes", () => {
  form({ sse: { url: "", credential_id: "c1" } });
  fireEvent.change(screen.getByRole("textbox"), { target: { value: "https://a.vn/e" } });
  fireEvent.blur(screen.getByRole("textbox"));
  expect(change).toHaveBeenLastCalledWith({ sse: { url: "https://a.vn/e", credential_id: "c1" } });
});

it("says why the stream is not connected and what was skipped", () => {
  state({ status: "retrying", code: "stream_refused", detail: "HTTP 404", skipped: 2 });
  expect(screen.getByRole("status").textContent).toContain("Not connected");
  expect(screen.getByText(/refused the connection. HTTP 404/)).toBeDefined();
  expect(screen.getByText(/at once\): 2/)).toBeDefined();
});

it("shows only the state while all is well", () => {
  state({ status: "connected", code: null, detail: null, skipped: 0 });
  expect(screen.getByText("Connected").parentElement?.querySelectorAll("p")).toHaveLength(1);
});
