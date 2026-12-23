// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import type { ReactNode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { I18nProvider } from "@/shared/i18n";

import { SignInPage } from "./sign-in-page";
import { SignUpPage } from "./sign-up-page";

const navigation = vi.hoisted(() => ({
  redirect: vi.fn<(path: string) => never>((path) => {
    throw new Error(`redirect:${path}`);
  }),
  useRouter: () => ({ replace: vi.fn<() => void>() }),
}));
vi.mock("next/navigation", () => navigation);

const queries = vi.hoisted(() => ({
  setup: {} as { data?: unknown; isError?: boolean },
  signUp: vi.fn<(variables: unknown, options: unknown) => void>(),
}));
vi.mock("./session-queries", () => ({
  useSetupStatus: () => queries.setup,
  useSignIn: () => ({ mutate: vi.fn<() => void>() }),
  useSignUp: () => ({ mutate: queries.signUp }),
}));

function show(page: ReactNode) {
  return render(<I18nProvider language="en">{page}</I18nProvider>);
}

function allowSignUp(allowed: boolean) {
  queries.setup = {
    data: { done: true, init_password_required: false, sign_up_allowed: allowed },
  };
}

describe("sign-up", () => {
  beforeEach(() => {
    queries.signUp.mockClear();
    allowSignUp(true);
  });
  afterEach(cleanup);

  it("sends the workspace and the account", () => {
    show(<SignUpPage />);

    fireEvent.change(screen.getByLabelText("Workspace name"), { target: { value: "Acme" } });
    fireEvent.change(screen.getByLabelText("Name"), { target: { value: "An" } });
    fireEvent.change(screen.getByLabelText("Email"), { target: { value: "an@example.com" } });
    fireEvent.change(screen.getByLabelText("Password"), { target: { value: "long-password" } });
    fireEvent.submit(screen.getByRole("button").closest("form") as HTMLFormElement);

    expect(queries.signUp.mock.calls[0]?.[0]).toEqual({
      body: {
        workspace_name: "Acme",
        name: "An",
        email: "an@example.com",
        password: "long-password",
      },
    });
  });

  it("goes back to sign-in where the operator does not allow it", () => {
    allowSignUp(false);

    expect(() => show(<SignUpPage />)).toThrow("redirect:/sign-in");
  });

  it("is linked from the sign-in page only where it is allowed", () => {
    show(<SignInPage />);
    expect(screen.getByRole("link").getAttribute("href")).toBe("/sign-up");
    cleanup();

    allowSignUp(false);
    show(<SignInPage />);
    expect(screen.queryByRole("link")).toBeNull();
  });
});
