import { readFileSync } from "node:fs";

import { NextRequest } from "next/server";
import { expect, it } from "vitest";

import { config, proxy } from "./proxy";

/** Read, not imported: the image is built from `web/` alone, without this file. */
const openapi = JSON.parse(
  readFileSync(new URL("../../api/openapi.json", import.meta.url), "utf8"),
) as { paths: Record<string, unknown> };

/** The matcher as Next reads the two forms used here: `/path/:rest*` and `/path/:one`. */
const matched = (path: string) =>
  config.matcher.some((pattern) =>
    pattern.endsWith("/:path*")
      ? path.startsWith(pattern.slice(0, -":path*".length))
      : new RegExp(`^${pattern.replace(/:\w+/g, "[^/]+")}$`).test(path),
  );

it("forwards every API path, public webhooks included", async () => {
  const paths = Object.keys(openapi.paths).map((path) => path.replace(/\{\w+\}/g, "x"));
  expect(paths).toContain("/hooks/workflows/x");
  const missed = [];
  for (const path of paths) {
    const response = matched(path)
      ? await proxy(new NextRequest(`http://localhost:3000${path}?a=1`))
      : null;
    const target = response?.headers.get("x-middleware-rewrite");
    if (!target?.endsWith(`${path}?a=1`)) missed.push(path);
  }
  expect(missed).toEqual([]);
});
