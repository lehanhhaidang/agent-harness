/**
 * Transport for the generated API client. It adds the CSRF header to unsafe
 * requests and, on a 401, refreshes the session once and retries the request.
 * Concurrent 401s share a single refresh call.
 */

import { HTTP_UNAUTHORIZED } from "./http-status";

export const CSRF_HEADER = "X-CSRF-Token";
/** Readable (non-HttpOnly) cookie the backend sets for double-submit CSRF. */
export const CSRF_COOKIE = "csrf_token";
/** Over HTTPS the backend prefixes session cookies with `__Host-`. */
export const SECURE_COOKIE_PREFIX = "__Host-";

const SAFE_METHODS = new Set(["GET", "HEAD", "OPTIONS", "TRACE"]);

export type AuthFetchOptions = {
  /** Absolute or same-origin URL of the session refresh endpoint. */
  refreshUrl: string;
  fetch?: typeof fetch;
  readCsrfToken?: () => string | undefined;
  /** Called when the refresh fails, e.g. to send the user to sign-in. */
  onSessionExpired?: () => void;
};

export function readCookie(name: string): string | undefined {
  if (typeof document === "undefined") return undefined;
  const prefix = `${name}=`;
  const match = document.cookie.split("; ").find((part) => part.startsWith(prefix));
  return match ? decodeURIComponent(match.slice(prefix.length)) : undefined;
}

/** The CSRF token from the secure (`__Host-`) cookie, or the plain one in local HTTP development. */
export function readCsrfCookie(): string | undefined {
  return readCookie(`${SECURE_COOKIE_PREFIX}${CSRF_COOKIE}`) ?? readCookie(CSRF_COOKIE);
}

export function createAuthFetch(options: AuthFetchOptions): typeof fetch {
  const baseFetch = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
  const readCsrfToken = options.readCsrfToken ?? readCsrfCookie;
  let pendingRefresh: Promise<boolean> | null = null;

  function withCsrf(request: Request): Request {
    const token = SAFE_METHODS.has(request.method) ? undefined : readCsrfToken();
    if (!token) return request;
    const headers = new Headers(request.headers);
    headers.set(CSRF_HEADER, token);
    return new Request(request, { headers });
  }

  function refreshSession(): Promise<boolean> {
    pendingRefresh ??= baseFetch(
      withCsrf(new Request(options.refreshUrl, { method: "POST", credentials: "include" })),
    )
      .then((response) => response.ok)
      .catch(() => false)
      .finally(() => {
        pendingRefresh = null;
      });
    return pendingRefresh;
  }

  return async (input, init) => {
    const request = new Request(input, init);
    const retry = request.clone();
    const response = await baseFetch(withCsrf(request));
    if (
      response.status !== HTTP_UNAUTHORIZED ||
      request.url === new Request(options.refreshUrl).url
    ) {
      return response;
    }
    if (!(await refreshSession())) {
      options.onSessionExpired?.();
      return response;
    }
    // Re-read the CSRF token: the refresh may have rotated it.
    return baseFetch(withCsrf(retry));
  };
}
