import { defineConfig } from "@hey-api/openapi-ts";

/**
 * Regenerate with `pnpm api:generate` after backend schema changes.
 * The backend writes its schema to `api/openapi.json`
 * (`uv run python -m scripts.export_openapi` in `api/`).
 */
export default defineConfig({
  input: "../api/openapi.json",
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
