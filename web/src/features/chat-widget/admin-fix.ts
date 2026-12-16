/**
 * Where an admin fixes an app that cannot answer yet (spec P2-08 example 15). Only for the console deployment,
 * where the chat runs inside the Admin UI: end users keep the generic message.
 *
 * The app id is read from the widget token's `app` claim for a link only; the token is not trusted here.
 */
export function adminFixHref(token: string | undefined): string | undefined {
  const payload = token?.split(".")[1];
  if (!payload) return undefined;
  try {
    const json = JSON.parse(atob(payload.replace(/-/g, "+").replace(/_/g, "/"))) as {
      app?: unknown;
    };
    return typeof json.app === "string" && /^[0-9a-f-]{36}$/i.test(json.app)
      ? `/agents/${json.app}`
      : undefined;
  } catch {
    return undefined;
  }
}
