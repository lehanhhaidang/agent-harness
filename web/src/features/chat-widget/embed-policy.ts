/** An origin as the API stores it: `scheme://host[:port]`, nothing else. */
const ORIGIN = /^https?:\/\/[a-z0-9.-]+(:\d{1,5})?$/;

/**
 * The `Content-Security-Policy` of a widget page: only the deployment's allowed
 * origins (plus `'self'` for `console` deployments) may frame it. With none, nobody may.
 */
export function widgetContentSecurityPolicy(
  allowedOrigins: readonly string[],
  allowSameOrigin = false,
): string {
  const sources = [
    ...(allowSameOrigin ? ["'self'"] : []),
    ...allowedOrigins.filter((origin) => ORIGIN.test(origin)),
  ];
  return `frame-ancestors ${sources.length ? sources.join(" ") : "'none'"}`;
}
