import { expect, it } from "vitest";

import { defaultEmbedding } from "./default-embedding";

const provider = (name: string, rest: object) => ({ name, label: name, configured: true, ...rest });

it("starts with the first configured provider that names a model", () => {
  expect(
    defaultEmbedding([
      provider("a", { configured: false, suggested_models: ["a-1"] }),
      provider("own-endpoint", { suggested_models: [] }),
      provider("b", { suggested_models: ["b-1", "b-2"] }),
    ]),
  ).toEqual({ provider: "b", model: "b-1" });
});

it("takes a lent model, and keywords only when nothing is configured", () => {
  expect(defaultEmbedding([provider("managed", { models: ["lent"] })])).toEqual({
    provider: "managed",
    model: "lent",
  });
  expect(defaultEmbedding([])).toEqual({ provider: null, model: null });
  expect(defaultEmbedding(undefined)).toEqual({ provider: null, model: null });
});
