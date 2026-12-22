import { describe, expect, it } from "vitest";

import type { AppResponse } from "@/shared/api";

import { readSettings } from "./app-settings-form";

const APP: AppResponse = {
  id: "app-1",
  name: "Support",
  model: { provider: "openai", model: "gpt-test" },
  show_tool_activity: false,
  memory_tokens: 32000,
  summarize_history: true,
  created_at: "2026-12-08T00:00:00Z",
};

describe("readSettings", () => {
  it("reads the fields a page shows and keeps every other saved value", () => {
    const form = new FormData();
    form.set("name", "  Help desk ");

    expect(readSettings(form, APP)).toEqual({
      name: "Help desk",
      model: { provider: "openai", model: "gpt-test" },
      show_tool_activity: false,
      memory_tokens: 32000,
      summarize_history: true,
    });
  });

  it("reads the model only when the model fields are on the page", () => {
    const form = new FormData();
    form.set("provider", "");
    form.set("model", "");

    expect(readSettings(form, APP).model).toEqual({ provider: null, model: null });
    expect(readSettings(form, APP).name).toBe("Support");
  });

  it("reads the conversation memory from the model page", () => {
    const form = new FormData();
    form.set("memory_tokens", "8000");

    expect(readSettings(form, APP).memory_tokens).toBe(8000);
  });
});
