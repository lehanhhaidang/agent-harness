import { describe, expect, it } from "vitest";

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
});
