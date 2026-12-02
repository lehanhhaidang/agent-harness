import { describe, expect, it, vi } from "vitest";

import { CSRF_HEADER, createAuthFetch, readCsrfCookie } from "./auth-fetch";

const API = "http://api.test";
const REFRESH_URL = `${API}/console/api/refresh`;

type Handler = (request: Request) => Response;

function fakeFetch(handler: Handler) {
  const calls: Request[] = [];
  const fetchFn = vi.fn<typeof fetch>(async (input, init) => {
    const request = new Request(input, init);
    calls.push(request);
    return handler(request);
  });
  return { calls, fetch: fetchFn };
}

describe("createAuthFetch", () => {
  it("adds the CSRF header to unsafe methods only", async () => {
    const backend = fakeFetch(() => new Response(null, { status: 204 }));
    const authFetch = createAuthFetch({
      refreshUrl: REFRESH_URL,
      fetch: backend.fetch,
      readCsrfToken: () => "token-1",
    });

    await authFetch(`${API}/items`);
    await authFetch(`${API}/items`, { method: "POST", body: "{}" });

    expect(backend.calls[0]?.headers.get(CSRF_HEADER)).toBeNull();
    expect(backend.calls[1]?.headers.get(CSRF_HEADER)).toBe("token-1");
  });

  it("refreshes once on 401 and retries the request with its body", async () => {
    let signedIn = false;
    const backend = fakeFetch((request) => {
      if (request.url === REFRESH_URL) {
        signedIn = true;
        return new Response(null, { status: 204 });
      }
      return new Response(null, { status: signedIn ? 200 : 401 });
    });
    const authFetch = createAuthFetch({ refreshUrl: REFRESH_URL, fetch: backend.fetch });

    const responses = await Promise.all([
      authFetch(`${API}/a`, { method: "POST", body: "payload" }),
      authFetch(`${API}/b`),
    ]);

    expect(responses.map((response) => response.status)).toEqual([200, 200]);
    expect(backend.calls.filter((request) => request.url === REFRESH_URL)).toHaveLength(1);
    const retried = backend.calls.findLast((request) => request.url === `${API}/a`);
    expect(await retried?.text()).toBe("payload");
  });

  it("returns the 401 and reports expiry when the refresh fails", async () => {
    const backend = fakeFetch(() => new Response(null, { status: 401 }));
    const onSessionExpired = vi.fn<() => void>();
    const authFetch = createAuthFetch({
      refreshUrl: REFRESH_URL,
      fetch: backend.fetch,
      onSessionExpired,
    });

    const response = await authFetch(`${API}/a`);

    expect(response.status).toBe(401);
    expect(onSessionExpired).toHaveBeenCalledOnce();
  });

  it("reads the secure __Host- CSRF cookie before the plain one", () => {
    vi.stubGlobal("document", { cookie: "csrf_token=plain; __Host-csrf_token=secure" });
    expect(readCsrfCookie()).toBe("secure");

    vi.stubGlobal("document", { cookie: "csrf_token=plain" });
    expect(readCsrfCookie()).toBe("plain");
    vi.unstubAllGlobals();
  });
});
