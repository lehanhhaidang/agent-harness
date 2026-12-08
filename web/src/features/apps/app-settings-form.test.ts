import { describe, expect, it } from "vitest";

import type { AppResponse } from "@/shared/api";

import { readSettings } from "./app-settings-form";

const APP = {
  id: "app-1",
  name: "Support",
  app_code: "code",
  site_key: "pk_x",
  allowed_origins: ["https://example.com"],
  model: { provider: "openai", model: "gpt-test" },
  anonymous_enabled: true,
  anonymous_role: "guest",
  jwt_issuer: "https://issuer.example",
  jwt_audience: null,
  jwks_url: null,
  roles_claim: "roles",
  history_enabled: true,
  created_at: "2026-12-08T00:00:00Z",
} as unknown as AppResponse;

describe("readSettings", () => {
  it("reads the fields a page shows and keeps every other saved value", () => {
    const form = new FormData();
    form.set("name", "  Help desk ");

    expect(readSettings(form, APP)).toEqual({
      name: "Help desk",
      allowed_origins: ["https://example.com"],
      model: { provider: "openai", model: "gpt-test" },
      anonymous_enabled: true,
      anonymous_role: "guest",
      jwt_issuer: "https://issuer.example",
      jwt_audience: null,
      jwks_url: null,
      roles_claim: "roles",
      history_enabled: true,
    });
  });

  it("reads the model only when the model fields are on the page", () => {
    const form = new FormData();
    form.set("provider", "");
    form.set("model", "");

    expect(readSettings(form, APP).model).toEqual({ provider: null, model: null });
    expect(readSettings(form, APP).name).toBe("Support");
  });
});
