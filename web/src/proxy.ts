import { type NextRequest, NextResponse } from "next/server";

import { widgetContentSecurityPolicy } from "@/features/chat-widget/embed-policy";
import { getEmbedSettings } from "@/shared/api";
import { apiOrigin } from "@/shared/api/api-origin";

const API_PATHS = [
  "/console/api/",
  "/widget/api/",
  "/v1/",
  "/workflow-forms/",
  "/workflow-answers/",
  "/hooks/",
];

function isApiPath(pathname: string): boolean {
  return pathname === "/health" || API_PATHS.some((prefix) => pathname.startsWith(prefix));
}

/**
 * Two jobs, both at request time so `API_ORIGIN` is read when the server
 * starts rather than baked in at build time (one image works everywhere):
 *
 * - API paths go to the API on the same origin as the pages, so the admin
 *   session cookies stay first-party and the widget needs no CORS. Public
 *   webhooks are among them: `PUBLIC_URL` points at this server.
 * - Widget pages (`/chat/<app code>`) may be framed only by the app's allowed
 *   origins. The browser enforces this through `frame-ancestors`, so another
 *   site cannot embed the widget even with the public site key.
 */
export async function proxy(request: NextRequest) {
  const { pathname, search } = request.nextUrl;
  if (isApiPath(pathname)) {
    return NextResponse.rewrite(new URL(`${pathname}${search}`, apiOrigin()));
  }
  if (["/s/", "/f/", "/a/"].some((prefix) => pathname.startsWith(prefix))) {
    const response = NextResponse.next();
    response.headers.set("Content-Security-Policy", "frame-ancestors 'none'");
    return response;
  }
  return withEmbedPolicy(pathname.split("/")[2] ?? "");
}

async function withEmbedPolicy(appCode: string) {
  const { data } = await getEmbedSettings({
    baseUrl: apiOrigin(),
    fetch: globalThis.fetch,
    path: { app_code: appCode },
  }).catch(() => ({ data: undefined }));
  const response = NextResponse.next();
  response.headers.set(
    "Content-Security-Policy",
    widgetContentSecurityPolicy(data?.allowed_origins ?? [], data?.allow_same_origin ?? false),
  );
  return response;
}

export const config = {
  matcher: [
    "/console/api/:path*",
    "/widget/api/:path*",
    "/v1/:path*",
    "/workflow-forms/:path*",
    "/workflow-answers/:path*",
    "/hooks/:path*",
    "/health",
    "/chat/:appCode",
    "/s/:code",
    "/f/:token",
    "/a/:token",
  ],
};
