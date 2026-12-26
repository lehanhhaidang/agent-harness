# 2. Accounts and workspaces

## What it does

People sign in to a **workspace**, which holds their agents, documents, and keys. One install can hold many workspaces that cannot see each other.

| Role | Can do |
|---|---|
| Owner | Everything in the workspace, including managing admins |
| Admin | Configure the workspace, manage members |
| Member | Only chat on private chat pages |
| System admin | Install-wide settings; sees workspace names and usage, never documents, chats, or keys |

**Main features**

- First-run setup that creates the first owner.
- Self sign-up, off by default. Each new account gets its own workspace.
- Password rules, password change, and reset by an owner or admin.
- System settings: sign-up, limits, provider keys, and the list of workspaces, which can be locked.
- Quotas per workspace: agents, knowledge bases, documents, storage, and monthly tokens of lent models. `0` means no limit, which is the default.

**Not supported yet:** email verification, reset links by email, invitations, and one account in several workspaces.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| Passwords | Argon2id (`argon2-cffi`) | Recommended by OWASP for new systems |
| Session | One-hour access token and 30-day refresh token in `HttpOnly` cookies | Scripts on the page cannot read them |
| Refresh | Replaced at every use, stored in Redis as a hash | A Redis dump holds no usable token |
| CSRF | Signed token in a cookie, sent back in a header | Another site cannot act for a signed-in admin |
| Guessing passwords | 5 failures lock an email for 15 minutes | Slows down attacks |
| Sign-up abuse | A limit per IP address, 5 per hour suggested | Stops mass registration |
| Isolation | A test walks every console route with an id from another workspace | A new route that is not covered fails the test |
| System routes | Answer `404` to everyone but the system admin | They do not reveal that they exist |

## Where the code is

`api/services/accounts/`, `api/services/system/`, `api/services/quotas/`, `api/adapters/auth/`, `web/src/features/{session,members,settings,system-admin}/`. User guide: [access and security](../../guide/09-access-and-security.md).

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| An id from another workspace gives the same answer as an id that does not exist | `test_workspace_isolation.py` |
| System rights come from `accounts.is_system_admin`, never from a workspace role | `controllers/console/admission.py` |
| The system admin never sees documents, chats, or keys of a workspace | `services/system/workspaces.py` |
| Tokens and emails are stored in Redis only as hashes | `adapters/auth/redis_stores.py` |
| A password reset ends every session of the account | `services/accounts/password_reset.py` |
| Limits are read when they are needed, not once at startup | `services/system/settings.py` |

### What changes together

| When you | Also change |
|---|---|
| Add a console route | Choose its admission: admin, any account, or system admin |
| Add a kind of quota | `QuotaDefaults`, `WorkspaceQuotas`, `require_room`, the usage page, and the system admin's page |
| Change the password rules | The API check and the list shown while typing |
| Add an install-wide setting | `services/system/contracts.py` and the system pages; it is stored in the database, not in the environment |
| Let one account join several workspaces | Sessions, admission, and sign-up; today each account belongs to one |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/services/accounts tests/unit/controllers
uv run pytest tests/integration/controllers/test_workspace_isolation.py tests/integration/controllers/test_system_admin.py   # needs Docker

# in web/
pnpm vitest run src/features/session src/features/members src/features/settings src/features/system-admin
```

### Already considered

| Idea | Decision |
|---|---|
| The system admin's area as a separate project | Reversed. It is part of this repository |
| Sign-up settings in the environment | Replaced by settings in the database |
| Resetting the owner's password from the Admin UI | Refused. It is done on the server with `scripts.reset_password` |

## Sources

| Source | What we took |
|---|---|
| [OWASP: password storage](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html) | Argon2id |
| [OWASP: CSRF prevention](https://cheatsheetseries.owasp.org/cheatsheets/Cross-Site_Request_Forgery_Prevention_Cheat_Sheet.html) | Signed double-submit token |
| An established open-source LLM app platform (read in its source) | Setup page, workspace roles, a chat-only role, sign-up switch |

**Our own choices:** the system admin works inside the same application and cannot read workspace content.
