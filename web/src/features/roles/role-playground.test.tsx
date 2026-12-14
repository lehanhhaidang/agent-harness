// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { useEffect } from "react";
import { I18nextProvider } from "react-i18next";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import type { RoleResponse } from "@/shared/api";
import { createI18n } from "@/shared/i18n";

import { RolePlayground } from "./role-playground";

const startPlaygroundSession = vi.fn<(options: unknown) => Promise<unknown>>();
vi.mock("@/shared/api", async (original) => ({
  ...(await original<typeof import("@/shared/api")>()),
  startPlaygroundSession: (options: unknown) => startPlaygroundSession(options),
}));
vi.mock("next/script", () => ({
  default: function Script({ onReady }: { onReady: () => void }) {
    useEffect(onReady, [onReady]);
    return null;
  },
}));

const init = vi.fn<(config: { appCode: string; container?: HTMLElement }) => void>();
const destroy = vi.fn<() => void>();
const role = (id: string, name: string) => ({ id, name, app_id: "a1" }) as unknown as RoleResponse;

function show(roles: RoleResponse[]) {
  render(
    <I18nextProvider i18n={createI18n("en")}>
      <RolePlayground roles={roles} roleId="r1" />
    </I18nextProvider>,
  );
}

beforeEach(() => {
  startPlaygroundSession.mockResolvedValue({
    data: { app_code: "play-1", token: "t", expires_in: 60 },
  });
  window.HarnessChat = {
    init: (config) => {
      init(config);
      return { destroy };
    },
  };
});

afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

describe("RolePlayground", () => {
  it("opens the app's playground chat as the role, inside the page", async () => {
    show([role("r1", "default")]);
    await waitFor(() => expect(init).toHaveBeenCalledTimes(1));
    expect(startPlaygroundSession).toHaveBeenCalledWith({
      path: { role_id: "r1" },
      throwOnError: true,
    });
    expect(init.mock.calls[0]?.[0].appCode).toBe("play-1");
    expect(init.mock.calls[0]?.[0].container).toBeInstanceOf(HTMLElement);
    expect(screen.queryByText("Chat as")).toBeNull();
  });

  it("starts over on New chat", async () => {
    show([role("r1", "default"), role("r2", "staff")]);
    await waitFor(() => expect(init).toHaveBeenCalledTimes(1));
    expect(screen.getByText("Chat as")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "New chat" }));
    await waitFor(() => expect(init).toHaveBeenCalledTimes(2));
    expect(destroy).toHaveBeenCalledTimes(1);
  });
});
