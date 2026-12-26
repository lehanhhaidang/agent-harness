import { describe, expect, it } from "vitest";

import { zAuditAction, zReadinessCheckCode } from "@/shared/api/generated/zod.gen";

import { resources, supportedLanguages } from "./resources";

function keyPaths(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value).flatMap(([key, child]) =>
    keyPaths(child, prefix ? `${prefix}.${key}` : key),
  );
}

/** The `{{variables}}` of every text, by key. A renamed one would show up as raw braces. */
function variables(value: unknown, prefix = ""): Record<string, string[]> {
  if (typeof value === "string") {
    return { [prefix]: [...new Set(value.match(/{{.*?}}/g))].toSorted() };
  }
  const entries = Object.entries(value ?? {});
  return Object.assign({}, ...entries.map(([key, child]) => variables(child, `${prefix}.${key}`)));
}

describe("locales", () => {
  const reference = keyPaths(resources.en).toSorted();

  it.each(supportedLanguages)("%s has exactly the English keys", (language) => {
    expect(keyPaths(resources[language]).toSorted()).toEqual(reference);
  });

  it.each(supportedLanguages)("%s uses the variables the English text gets", (language) => {
    expect(variables(resources[language])).toEqual(variables(resources.en));
  });

  it.each(supportedLanguages)(
    "%s does not name the project as it was called before",
    (language) => {
      expect(JSON.stringify(resources[language])).not.toMatch(/harness/i);
    },
  );

  it("translates every OpenAPI AuditAction", () => {
    const keys = new Set(Object.keys(resources.en.common.audit.actions));
    for (const action of zAuditAction.options) {
      expect(keys.has(action.replace(".", "_"))).toBe(true);
    }
  });

  it("translates every OpenAPI ReadinessCheckCode", () => {
    const keys = new Set(Object.keys(resources.en.common.readiness.checks));
    for (const code of zReadinessCheckCode.options) {
      expect(keys.has(code)).toBe(true);
    }
  });
});
