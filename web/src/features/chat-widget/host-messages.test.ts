import { describe, expect, it } from "vitest";

import { readHostMessage, safeTheme } from "./host-messages";

const parent = {};
const ORIGIN = "https://shop.example";
const allowed = [ORIGIN];
const init = { type: "harness:init", siteKey: "pk_1", signedIn: false, theme: {} };

describe("readHostMessage", () => {
  it("accepts an allowlisted message from the parent on an allowed origin", () => {
    const message = readHostMessage(
      { data: init, origin: "https://shop.example", source: parent as MessageEventSource },
      parent,
      allowed,
    );

    expect(message).toMatchObject({ type: "harness:init", siteKey: "pk_1" });
  });

  it("rejects other origins and other windows", () => {
    const other = {} as MessageEventSource;
    expect(
      readHostMessage(
        { data: init, origin: "https://evil.example", source: parent as MessageEventSource },
        parent,
        allowed,
      ),
    ).toBeNull();
    expect(
      readHostMessage({ data: init, origin: ORIGIN, source: other }, parent, allowed),
    ).toBeNull();
  });

  it("rejects unknown types and invalid payloads", () => {
    const source = parent as MessageEventSource;
    const origin = ORIGIN;
    expect(
      readHostMessage({ data: { type: "harness:eval" }, origin, source }, parent, allowed),
    ).toBeNull();
    expect(
      readHostMessage({ data: { ...init, signedIn: "yes" }, origin, source }, parent, allowed),
    ).toBeNull();
    expect(readHostMessage({ data: "harness:init", origin, source }, parent, allowed)).toBeNull();
  });

  it("accepts console session grants and rejects malformed session payloads", () => {
    const source = parent as MessageEventSource;
    const valid = readHostMessage(
      {
        data: {
          type: "harness:session",
          requestId: "req-1",
          session: { token: "wt_123", expiresIn: 3600 },
        },
        origin: ORIGIN,
        source,
      },
      parent,
      allowed,
    );
    expect(valid).toEqual({
      type: "harness:session",
      requestId: "req-1",
      session: { token: "wt_123", expiresIn: 3600 },
    });
    expect(
      readHostMessage(
        {
          data: {
            type: "harness:session",
            requestId: "req-1",
            session: { token: "wt_123", expiresIn: 0 },
          },
          origin: ORIGIN,
          source,
        },
        parent,
        allowed,
      ),
    ).toBeNull();
  });
});

describe("safeTheme", () => {
  it("keeps only color and radius variables with plain values", () => {
    expect(
      safeTheme({
        "--color-primary": "#0a7",
        "--radius-panel": "4px",
        "--font-sans": "Comic Sans",
        "--color-surface": "red; background: url(x)",
      }),
    ).toEqual([
      ["--color-primary", "#0a7"],
      ["--radius-panel", "4px"],
    ]);
  });
});
