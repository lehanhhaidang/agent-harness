// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { SignUpSettingsPage } from "./sign-up-settings-page";
import { WorkspacesPage } from "./workspaces-page";

vi.mock("@/features/session", () => ({ useCurrentAdmin: () => ({ workspace_id: "w-mine" }) }));

const calls = vi.hoisted(() => ({
  save: vi.fn<(variables: unknown, options: unknown) => void>(),
  lock: vi.fn<(variables: unknown) => void>(),
  list: vi.fn<(search: string, offset: number) => void>(),
}));
const workspace = (id: string, name: string, locked: boolean) => ({
  id,
  name,
  locked,
  owner_name: "An",
  owner_email: "an@example.com",
  created_at: "2026-12-01T00:00:00Z",
  last_sign_in_at: null,
  members: 1,
  agents: 2,
  knowledge_bases: 1,
  documents: 3,
  stored_bytes: 2048,
});
vi.mock("./system-queries", () => ({
  WORKSPACES_PER_PAGE: 20,
  useSignUpSettings: () => ({ data: { enabled: false, max_per_ip_per_hour: 5 } }),
  useSaveSignUpSettings: () => ({ mutate: calls.save }),
  useSystemWorkspaces: (search: string, offset: number) => {
    calls.list(search, offset);
    return {
      data: {
        total: 45,
        items: [workspace("w-mine", "Default", false), workspace("w-2", "Interviewer", false)],
      },
    };
  },
  useLockWorkspace: () => ({ mutate: calls.lock }),
}));

function show(page: ReactNode) {
  return render(
    <I18nProvider language="en">
      <ToastProvider>{page}</ToastProvider>
    </I18nProvider>,
  );
}

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

it("switches sign-up on with its limit", () => {
  show(<SignUpSettingsPage />);

  fireEvent.click(screen.getByRole("switch"));
  fireEvent.submit(screen.getByRole("button", { name: "Save" }).closest("form") as HTMLFormElement);

  expect(calls.save.mock.calls[0]?.[0]).toEqual({
    body: { enabled: true, max_per_ip_per_hour: 5 },
  });
});

it("locks another workspace after a confirmation, never your own", () => {
  show(<WorkspacesPage />);

  expect(screen.getByText("Your workspace")).toBeTruthy();
  const [lock, ...others] = screen.getAllByRole("button", { name: "Lock" });
  expect(others).toEqual([]);
  fireEvent.click(lock as HTMLElement);
  fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Lock" }));

  expect(calls.lock.mock.calls[0]?.[0]).toEqual({
    path: { workspace_id: "w-2" },
    body: { locked: true },
  });
});

it("goes back to the first page when the search changes", () => {
  show(<WorkspacesPage />);

  fireEvent.click(screen.getByRole("button", { name: "Next" }));
  expect(calls.list).toHaveBeenLastCalledWith("", 20);
  fireEvent.change(screen.getByRole("searchbox"), { target: { value: "inter" } });

  expect(calls.list).toHaveBeenLastCalledWith("inter", 0);
});
