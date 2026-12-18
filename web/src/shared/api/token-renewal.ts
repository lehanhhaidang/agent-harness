/** Renew short-lived widget / standalone session tokens this many seconds before expiry. */
export const TOKEN_RENEW_BEFORE_SECONDS = 60;
const MIN_RENEW_DELAY_SECONDS = 30;
const MS_PER_SECOND = 1000;

/** Milliseconds until the next token refresh, or `false` when no expiry is known yet. */
export function tokenRenewalDelayMs(expiresInSeconds: number | undefined): number | false {
  if (!expiresInSeconds) return false;
  return (
    Math.max(expiresInSeconds - TOKEN_RENEW_BEFORE_SECONDS, MIN_RENEW_DELAY_SECONDS) * MS_PER_SECOND
  );
}
