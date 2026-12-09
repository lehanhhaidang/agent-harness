# P6-02: Sign-up and email verification

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Let people create their own account when the install allows it, with email verification and password reset. ([P6 step 2](../phases/P6.md#2-sign-up-and-email-verification)).

## 2. Behavior (outline)

Sources: the phase plan's decisions and their basis.

- `ALLOW_REGISTER` off: the sign-up page is hidden and the endpoint answers `403 sign_up_disabled`.
- Sign-up with name, email, password; a 6-digit code (or link) sent through the install SMTP; the account is active after verification; codes expire in 15 minutes and are rate limited.
- Password reset by email with the same mechanism.
- Install SMTP settings from the environment (step 1).

## 3. Access and limits

- Anyone may sign up when allowed; rate limits per IP and per email.

## 4. Not in this step

- See the phase plan's other steps and "Later".

## 5. Open questions

- None (6-digit code, settled 2026-12-09).
