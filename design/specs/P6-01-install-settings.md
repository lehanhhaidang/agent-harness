# P6-01: Install settings

**Status:** skeleton. Research the open questions, write the full behavior examples, and get the owner's approval before coding.

## 1. Goal

Read install-wide settings from the environment, so one install can allow sign-up, workspace creation, and default quotas, before a superadmin layer exists ([P6 step 1](../phases/P6.md#1-install-settings)).

## 2. Behavior (outline)

Sources: the phase plan's decisions; the reference platform's `ALLOW_REGISTER` and `ALLOW_CREATE_WORKSPACE`.

- `ALLOW_REGISTER` (default off), `ALLOW_CREATE_WORKSPACE` (default off), install SMTP (`SMTP_HOST`, `SMTP_PORT`, `SMTP_TLS`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM`), and default quotas (`QUOTA_*`, empty means unlimited).
- `GET /console/api/install` returns which features are on (no secrets), for the sign-in page and the Admin UI.
- Each action refused when its setting is off, with a clear code (`sign_up_disabled`, `workspace_creation_disabled`).

## 3. Access and limits

- Operator configuration through the environment only.

## 4. Not in this step

- The superadmin layer (later).

## 5. Open questions

- None.
