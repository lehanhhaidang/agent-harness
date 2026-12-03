/**
 * Where the Next server reaches the API when it is not behind the reverse
 * proxy: the dev rewrites and the widget's embed-policy lookup use it.
 * Server-side only; the browser always calls the API on its own origin.
 */
export function apiOrigin(): string {
  return process.env.API_ORIGIN ?? "http://localhost:5001";
}
