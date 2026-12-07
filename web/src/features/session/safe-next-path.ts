/**
 * Validate a post-sign-in `next` path against open-redirect attacks (OWASP):
 * accept only same-origin relative paths starting with a single `/` and containing no backslashes.
 */
export function safeNextPath(raw: string | null | undefined, fallback = "/apps"): string {
  const trimmed = raw?.trim() ?? "";
  if (!trimmed.startsWith("/") || trimmed.startsWith("//") || trimmed.includes("\\")) {
    return fallback;
  }
  return trimmed;
}
