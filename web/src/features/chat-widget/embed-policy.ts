/** An origin as the API stores it: `scheme://host[:port]`, nothing else. */
const ORIGIN = /^https?:\/\/[a-z0-9.-]+(:\d{1,5})?$/;

/**
 * The `Content-Security-Policy` of a widget page: only the app's allowed
 * origins may frame it. With none (or an unknown app), nobody may.
 */
export function widgetContentSecurityPolicy(allowedOrigins: readonly string[]): string {
  const origins = allowedOrigins.filter((origin) => ORIGIN.test(origin));
  return `frame-ancestors ${origins.length ? origins.join(" ") : "'none'"}`;
}
