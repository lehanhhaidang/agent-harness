import { type NextRequest, NextResponse } from "next/server";

import { widgetContentSecurityPolicy } from "@/features/chat-widget/embed-policy";
import { getEmbedSettings } from "@/shared/api";
import { apiOrigin } from "@/shared/api/api-origin";

/**
 * Widget pages (`/chat/<app code>`) may be framed only by the app's allowed
 * origins. The browser enforces this through `frame-ancestors`, so another
 * site cannot embed the widget even with the public site key.
 */
export async function proxy(request: NextRequest) {
  const appCode = request.nextUrl.pathname.split("/")[2] ?? "";
  const { data } = await getEmbedSettings({
    baseUrl: apiOrigin(),
    fetch: globalThis.fetch,
    path: { app_code: appCode },
  }).catch(() => ({ data: undefined }));
  const response = NextResponse.next();
  response.headers.set(
    "Content-Security-Policy",
    widgetContentSecurityPolicy(data?.allowed_origins ?? []),
  );
  return response;
}

export const config = {
  matcher: "/chat/:appCode",
};
