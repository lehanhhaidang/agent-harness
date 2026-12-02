import { describe, expect, it } from "vitest";

import { resources, supportedLanguages } from "./resources";

function keyPaths(value: unknown, prefix = ""): string[] {
  if (typeof value !== "object" || value === null) return [prefix];
  return Object.entries(value).flatMap(([key, child]) =>
    keyPaths(child, prefix ? `${prefix}.${key}` : key),
  );
}

describe("locales", () => {
  const reference = keyPaths(resources.en).toSorted();

  it.each(supportedLanguages)("%s has exactly the English keys", (language) => {
    expect(keyPaths(resources[language]).toSorted()).toEqual(reference);
  });
});
