/**
 * Where the Next server reaches the API. `src/proxy.ts` forwards the API paths
 * there and looks up widget embed settings. Read at request time, so a built
 * image takes it from the environment it runs in. Server-side only; the
 * browser always calls the API on the pages' own origin.
 */
export function apiOrigin(): string {
  return process.env.API_ORIGIN ?? "http://localhost:5001";
}
