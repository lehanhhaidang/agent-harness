import { describe, expect, it } from "vitest";

import { widgetContentSecurityPolicy } from "./embed-policy";

describe("widgetContentSecurityPolicy", () => {
  it("lets only the allowed origins frame the widget", () => {
    expect(widgetContentSecurityPolicy(["https://shop.example", "http://localhost:8080"])).toBe(
      "frame-ancestors https://shop.example http://localhost:8080",
    );
  });

  it("forbids framing without allowed origins", () => {
    expect(widgetContentSecurityPolicy([])).toBe("frame-ancestors 'none'");
  });

  it("drops anything that is not a plain origin", () => {
    expect(widgetContentSecurityPolicy(["https://a.example; script-src *", "*"])).toBe(
      "frame-ancestors 'none'",
    );
  });

  it("allows same-origin framing when enabled for console deployments", () => {
    expect(widgetContentSecurityPolicy([], true)).toBe("frame-ancestors 'self'");
    expect(widgetContentSecurityPolicy(["https://shop.example"], true)).toBe(
      "frame-ancestors 'self' https://shop.example",
    );
  });
});
