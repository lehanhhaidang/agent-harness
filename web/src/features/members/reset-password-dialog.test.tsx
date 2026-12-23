// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { I18nextProvider } from "react-i18next";
import { afterEach, expect, it, vi } from "vitest";

import type { MemberResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";
import { ToastProvider } from "@/shared/ui";

import { ResetPasswordDialog } from "./reset-password-dialog";

const sent = vi.hoisted(() => [] as unknown[]);

vi.mock("@/features/session", () => import("@/features/session/new-password-field"));
vi.mock("./members-queries", () => ({
  useResetMemberPassword: () => ({
    isError: false,
    isPending: false,
    reset: () => {},
    mutate: (variables: unknown, options: { onSuccess: () => void }) => {
      sent.push(variables);
      options.onSuccess();
    },
  }),
}));

afterEach(cleanup);

it("sends the new password of the chosen member and closes", async () => {
  const member = { account_id: "a1", name: "An" } as MemberResponse;
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <ToastProvider>
        <ResetPasswordDialog member={member} />
      </ToastProvider>
    </I18nextProvider>,
  );
  fireEvent.click(screen.getByRole("button", { name: "Reset password" }));
  const input = screen.getByLabelText("New password");
  fireEvent.change(input, { target: { value: "Matkhau1" } });
  fireEvent.submit(input);

  expect(sent).toEqual([{ path: { account_id: "a1" }, body: { password: "Matkhau1" } }]);
  await waitFor(() => expect(screen.queryByLabelText("New password")).toBeNull());
  expect(screen.getByText("New password set for An.")).not.toBeNull();
});
