// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { AccountPage } from "./account-page";
import { SettingsLayout } from "./settings-layout";
import { UploadsPage } from "./uploads-page";

const route = vi.hoisted(() => ({ path: "/settings/general" }));
vi.mock("next/navigation", () => ({ usePathname: () => route.path }));
vi.mock("@/features/session", async () => ({
  ...(await import("@/features/session/new-password-field")),
  useCurrentAdmin: () => ({ name: "An", email: "an@example.com", workspace_name: "Acme" }),
}));

const calls = vi.hoisted(() => ({
  password: vi.fn<(variables: unknown, options: unknown) => void>(),
  uploads: vi.fn<(variables: unknown, options: unknown) => void>(),
}));
vi.mock("./settings-queries", () => ({
  useRenameMe: () => ({ mutate: vi.fn<() => void>() }),
  useChangePassword: () => ({ mutate: calls.password }),
  useUploadLimits: () => ({
    data: {
      max_file_mb: 20,
      ceiling_mb: 100,
      allowed_extensions: ["pdf"],
      supported_extensions: ["pdf", "txt"],
    },
  }),
  useSetUploadLimits: () => ({ mutate: calls.uploads }),
}));

function show(page: ReactNode) {
  return render(
    <I18nProvider language="en">
      <ToastProvider>{page}</ToastProvider>
    </I18nProvider>,
  );
}

const submitWith = (button: string) =>
  fireEvent.submit(screen.getByRole("button", { name: button }).closest("form") as HTMLFormElement);

beforeEach(() => vi.clearAllMocks());
afterEach(cleanup);

it("marks the open section in the settings menu", () => {
  show(<SettingsLayout>page</SettingsLayout>);

  const current = screen.getAllByRole("link").filter((link) => link.hasAttribute("aria-current"));
  expect(current.map((link) => link.getAttribute("href"))).toEqual(["/settings/general"]);
});

it("changes the password with the current one", () => {
  show(<AccountPage />);

  fireEvent.change(screen.getByLabelText("Current password"), { target: { value: "old-one" } });
  fireEvent.change(screen.getByLabelText("New password"), { target: { value: "New-password1" } });
  submitWith("Change password");

  expect(calls.password.mock.calls[0]?.[0]).toEqual({
    body: { current_password: "old-one", new_password: "New-password1" },
  });
});

it("saves the upload size and the ticked file types", () => {
  show(<UploadsPage />);

  fireEvent.change(screen.getByLabelText("Largest file (MB)"), { target: { value: "50" } });
  fireEvent.click(screen.getByRole("checkbox", { name: "TXT" }));
  submitWith("Save");

  expect(calls.uploads.mock.calls[0]?.[0]).toEqual({
    body: { max_file_mb: 50, allowed_extensions: ["pdf", "txt"] },
  });
});
