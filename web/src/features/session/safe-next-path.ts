import { ROUTES } from "@/shared/routes";

const PLACEHOLDER_ORIGIN = "http://next-path.invalid";
// Browsers drop tab and newline characters from URLs, so `/\t/evil.example` would become `//evil.example`.
// eslint-disable-next-line no-control-regex
const UNSAFE_CHARACTERS = /[\\\u0000-\u001f\u007f]/;

/**
 * Validate a post-sign-in `next` path against open-redirect attacks (OWASP):
 * accept only same-origin relative paths starting with a single `/`, with no backslashes or
 * control characters, that still resolve to the same origin once parsed as a URL.
 */
export function safeNextPath(
  raw: string | null | undefined,
  fallback: string = ROUTES.agents,
): string {
  const trimmed = raw?.trim() ?? "";
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || UNSAFE_CHARACTERS.test(trimmed)) {
    return fallback;
  }
  let url: URL;
  try {
    url = new URL(trimmed, PLACEHOLDER_ORIGIN);
  } catch {
    return fallback;
  }
  if (url.origin !== PLACEHOLDER_ORIGIN) return fallback;
  return `${url.pathname}${url.search}${url.hash}`;
}
