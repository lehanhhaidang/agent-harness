import { readdirSync, readFileSync } from "node:fs";
import { join, resolve } from "node:path";

import { expect, it } from "vitest";

import english from "@/shared/i18n/locales/en/workflow-execution.json";

/** Codes the API gives a refused run or a failed step, read from its source so that none is forgotten here. */
function codes(): Set<string> {
  const api = resolve(__dirname, "../../../../api");
  const found = new Set<string>();
  for (const folder of ["domain", "services", "adapters", "repositories"]) {
    const root = join(api, folder, "workflows");
    for (const name of readdirSync(root).filter((file) => file.endsWith(".py"))) {
      const source = readFileSync(join(root, name), "utf8");
      for (const match of source.matchAll(
        /(?:(?:NodeFailedError|TestProblemError|CollectionError)\(\s*|\bcode=)"([a-z_]+)"/g,
      ))
        found.add(match[1]!);
    }
  }
  return found;
}

it("explains every run error of the API", () => {
  const known = codes();
  expect(known.size).toBeGreaterThan(50);
  expect([...known].filter((code) => !(code in english.workflows.execution.errors))).toEqual([]);
});
