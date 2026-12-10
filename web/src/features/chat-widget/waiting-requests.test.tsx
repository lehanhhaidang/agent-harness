// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, describe, expect, it, vi } from "vitest";

import type { InputRequest } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { type Decide, WaitingRequests } from "./waiting-requests";

const REQUEST: InputRequest = {
  request_id: "r1",
  tool: "crm__create_ticket",
  label: "Create a ticket",
  approver: "end_user",
  expires_at: new Date(Date.now() + 30 * 60_000).toISOString(),
  arguments: { title: "Broken", body: { urgent: true }, note: "x".repeat(400) },
  descriptions: { title: "Title of the ticket" },
};

function show(request: InputRequest, onDecide: Decide) {
  const waiting = { requests: [request], outcomes: {} };
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <WaitingRequests waiting={waiting} onDecide={onDecide} />
    </I18nextProvider>,
  );
}

afterEach(cleanup);

describe("WaitingRequests", () => {
  it("shows what will happen in words and sends one decision", async () => {
    const onDecide = vi.fn<Decide>(() => new Promise(() => {}));
    show(REQUEST, onDecide);

    expect(screen.getByRole("region", { name: "Confirm: Create a ticket" })).toBeTruthy();
    expect(screen.getByText("Title of the ticket")).toBeTruthy();
    expect(screen.getByText("urgent")).toBeTruthy();
    expect(screen.getByText("Yes")).toBeTruthy();
    expect(screen.getByRole("button", { name: "Show more" })).toBeTruthy();
    const confirm = screen.getByRole("button", { name: "Confirm" });
    fireEvent.click(confirm);
    fireEvent.click(confirm);

    expect(onDecide.mock.calls).toEqual([["r1", "approve"]]);
  });

  it("keeps the card and says so when the answer could not be sent", async () => {
    show(REQUEST, async () => "failed");

    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));

    await waitFor(() => expect(screen.getByRole("alert").textContent).toContain("Try again"));
    expect(screen.getByRole("button", { name: "Confirm" }).hasAttribute("disabled")).toBe(false);
  });

  it("never shows the raw name of a tool and gives no buttons for an admin's decision", () => {
    show({ ...REQUEST, label: null, approver: "admin", arguments: null }, async () => "ok");

    expect(screen.getByText("Waiting for approval: a tool")).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    expect(document.body.textContent).not.toContain("crm__");
  });
});
