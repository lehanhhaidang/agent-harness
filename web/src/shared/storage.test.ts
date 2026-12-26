// @vitest-environment jsdom
import { beforeEach, describe, expect, it } from "vitest";

import {
  MOVE_OLD_STORAGE_SCRIPT,
  STANDALONE_SESSION_PREFIX,
  THEME_STORAGE_KEY,
  WIDGET_SESSION_ID_KEY,
} from "./storage";

const runScript = () => window.eval(MOVE_OLD_STORAGE_SCRIPT);

describe("values saved before the rename", () => {
  beforeEach(() => localStorage.clear());

  it("moves them to the new keys", () => {
    localStorage.setItem("harness-chat-session", "visitor");
    localStorage.setItem("harness-standalone-session:abc", "guest");
    localStorage.setItem("harness.sidebar.expanded", "false");
    runScript();
    expect(localStorage.getItem(WIDGET_SESSION_ID_KEY)).toBe("visitor");
    expect(localStorage.getItem(`${STANDALONE_SESSION_PREFIX}abc`)).toBe("guest");
    expect(localStorage.getItem("dawkeep.sidebar.expanded")).toBe("false");
    expect(Object.keys(localStorage).filter((key) => key.startsWith("harness"))).toEqual([]);
  });

  it("keeps a value already saved under the new key, and leaves other keys alone", () => {
    localStorage.setItem("harness-theme", "light");
    localStorage.setItem(THEME_STORAGE_KEY, "dark");
    localStorage.setItem("workflow.recent", "[]");
    runScript();
    expect(localStorage.getItem(THEME_STORAGE_KEY)).toBe("dark");
    expect(localStorage.getItem("workflow.recent")).toBe("[]");
  });
});
