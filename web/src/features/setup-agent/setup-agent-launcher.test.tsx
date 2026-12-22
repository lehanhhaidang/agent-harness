// @vitest-environment jsdom
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";

const state = vi.hoisted(() => ({ pathname: "/agents", ready: false }));
vi.mock("next/navigation", () => ({ usePathname: () => state.pathname }));
vi.mock("next/script", () => ({ default: () => null }));
vi.mock("react-i18next", () => ({ useTranslation: () => ({ t: (key: string) => key }) }));
vi.mock("@/features/apps", () => ({ useActiveConsoleDeployment: () => ({ data: undefined }) }));
vi.mock("./setup-agent-queries", () => ({
  useSetupAgent: () => ({ data: { enabled: true, ready: state.ready } }),
}));
vi.mock("./setup-welcome", () => ({ SetupWelcome: () => <p>welcome</p> }));

const panelState = await import("./setup-agent-panel-state");
const { SetupAgentButton, SetupAgentLauncher } = await import("./setup-agent-launcher");

/** A page load: the in-memory choice is gone, `localStorage` is not. */
function load({ docked = false } = {}) {
  cleanup();
  panelState.forgetSetupAgentChoice();
  render(
    <>
      {docked ? <SetupAgentButton /> : null}
      <SetupAgentLauncher docked={docked} />
    </>,
  );
}
const panel = () => screen.queryByRole("region", { name: "setupAgent.title" });
const toggle = () => screen.getByRole("button", { name: "setupAgent.title" });

beforeEach(() => {
  localStorage.clear();
  state.pathname = "/agents";
  state.ready = false;
});
afterEach(cleanup);

it("W2-13: introduces itself on the home page until closed, also after a reload", () => {
  load();
  expect(panel()).toBeTruthy();
  fireEvent.click(screen.getByRole("button", { name: "setupAgent.close" }));
  expect(panel()).toBeNull();
  load();
  expect(panel()).toBeNull();
  fireEvent.click(toggle());
  expect(panel()).toBeTruthy();
});

it.each(["/workflows", "/workflows/w1", "/knowledge"])("stays closed on %s", (pathname) => {
  state.pathname = pathname;
  load();
  expect(panel()).toBeNull();
});

it("does not open by itself once it has a model", () => {
  state.ready = true;
  load();
  expect(panel()).toBeNull();
});

it("has no floating button in the editor, and docks beside it", () => {
  state.pathname = "/workflows/w1";
  load({ docked: true });
  expect(screen.getAllByRole("button", { name: "setupAgent.title" })).toHaveLength(1);
  fireEvent.click(toggle());
  expect(panel()?.className).toContain("md:sticky");
});
