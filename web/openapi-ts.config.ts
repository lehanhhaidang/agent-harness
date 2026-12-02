import { existsSync } from "node:fs";

import { defineConfig } from "@hey-api/openapi-ts";

/**
 * Regenerate with `pnpm api:generate` after backend schema changes.
 * The backend writes its schema to `api/openapi.json`; until that file exists,
 * the committed fixture keeps the generated client and its consumers compiling.
 */
const backendSchema = "../api/openapi.json";
const fixtureSchema = "./openapi/fixture.json";

export default defineConfig({
  input: existsSync(backendSchema) ? backendSchema : fixtureSchema,
  output: {
    path: "src/shared/api/generated",
  },
  plugins: [
    {
      name: "@hey-api/client-fetch",
      runtimeConfigPath: "./src/shared/api/client-config",
    },
    "zod",
    {
      name: "@hey-api/sdk",
      validator: true,
    },
    "@tanstack/react-query",
  ],
});
