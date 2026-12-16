import { describe, expect, it } from "vitest";

import { adminFixHref } from "./admin-fix";

function token(payload: object): string {
  const part = btoa(JSON.stringify(payload))
    .replace(/\+/g, "-")
    .replace(/\//g, "_")
    .replace(/=+$/, "");
  return `header.${part}.signature`;
}

describe("adminFixHref", () => {
  it("points at the app's Overview", () => {
    const app = "01a255e7-5f7e-718f-8ae8-98dacb0b6884";
    expect(adminFixHref(token({ app }))).toBe(`/agents/${app}`);
  });

  it("gives nothing for missing or odd values", () => {
    expect(adminFixHref(undefined)).toBeUndefined();
    expect(adminFixHref("not-a-token")).toBeUndefined();
    expect(adminFixHref(token({ app: "../../evil" }))).toBeUndefined();
  });
});
