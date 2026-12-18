import { readFileSync } from "node:fs";
import path from "node:path";
import { describe, expect, it } from "vitest";

import { MESSAGE_PREFIX } from "@/features/chat-widget/chat-constants";

import { DEFAULT_ACCENT, RADIUS_PX } from "./appearance-constants";

const embedSource = readFileSync(path.resolve(process.cwd(), "public/embed.js"), "utf8");

/** Plain JS `public/embed.js` cannot import TypeScript modules, so this contract test guards shared constants. */
describe("public/embed.js contract", () => {
  it("uses the same postMessage prefix as the widget bridge", () => {
    expect(embedSource).toContain(`var PREFIX = "${MESSAGE_PREFIX}";`);
  });

  it("uses the same default accent color as AppearanceSettings", () => {
    expect(embedSource).toContain(`background:${DEFAULT_ACCENT};`);
  });

  it("uses the same radius map as AppearanceSettings", () => {
    expect(embedSource).toContain(
      `var RADIUS_PX = { sm: "${RADIUS_PX.sm}", md: "${RADIUS_PX.md}", lg: "${RADIUS_PX.lg}" };`,
    );
  });
});
