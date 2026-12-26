# 15. Security

## What it does

The rules that keep one user, workspace, or outside service from harming another. The first part describes this project. The [checklist](#checklist-for-any-project) at the end holds for any service that takes addresses, files, secrets, or requests from people it does not know.

**One idea behind most of it:** everything that comes from outside costs something or reaches something. Before using it, ask who chose it, where it leads, and how large it can get.

## Technology and techniques

| Need | What we use | Why |
|---|---|---|
| An address someone typed | `ssrfguard` behind `OutboundHttp`: resolve the name, check the IP, connect to that same IP | A name can point inside the network, or change between the check and the connection |
| Time of an outgoing request | One limit for the whole request | A limit per read never ends when the other side sends a byte at a time |
| Many slow requests at once | A fixed number of threads per kind of work | One slow address cannot take every thread |
| Size of an incoming request | FastAPI's `max_body_size`, 1 MB unless a route states more | A body is read before signing in is checked |
| Office files | The unpacked size is checked before a library opens them | A small file can unpack to gigabytes |
| Work that stops a worker | Counted, and given up after two tries | A task that comes back forever stops the queue |
| Memory of a container | `mem_limit` in compose | One process cannot take it from the database |
| Stored secrets | AES-GCM, bound to the workspace and the row | A value copied to another row cannot be read |
| Showing a secret | Only a masked form | Forms can be edited without the server sending secrets |
| Using a secret | Only at the address it was entered for | Whoever sees the mask cannot send the secret elsewhere |
| Passwords | Argon2id, and a limit on failed sign-ins per email | |
| Session cookies | `HttpOnly`, `SameSite=Lax`, a CSRF token bound to the account | |
| End users | Short-lived ES256 tokens signed by the host site | Identity never comes from the chat |
| Answers a workflow writes | Fixed content type, no headers that act on the browser | They share their origin with the Admin UI |
| XML | `defusedxml` without DTDs | Entities can grow without end or read files |
| Code a model writes | A separate process without network, settings, or database | Escaping the interpreter gains nothing |
| Documents given to a model | Marked as data; risky tools ask a person | A document can contain instructions |

## Where the code is

| Part | Where |
|---|---|
| Outgoing requests | `api/libs/outbound_http.py`, `api/extensions/outbound.py` |
| Key sets of host sites | `api/adapters/auth/host_tokens.py` |
| Request sizes | `api/controllers/body_limits.py`, `api/app.py` |
| Uploaded files | `api/services/files/checks.py` |
| Secrets in forms | `api/services/providers/credentials.py` |
| Encryption | `api/adapters/crypto/credential_cipher.py` |
| Sign-in and CSRF | `api/services/accounts/`, `api/controllers/console/admission.py` |
| Webhook answers | `api/domain/workflows/replies.py`, `api/controllers/workflow_hooks.py` |
| Sandbox | `api/sandbox_service/`, `docker/docker-compose.yaml` |

## Before you change it

### Must stay true

| Rule | Where it lives |
|---|---|
| A URL that an admin, a user, or a model can influence is requested only through `OutboundHttp` | `libs/outbound_http.py` |
| An error does not tell whether something exists at a refused address | `TokenFailureReason` |
| Every route has a body limit; a route that takes a file states its own | `tests/unit/test_request_size.py` |
| No library opens an Office file before `check_unpacked_size` | `services/files/checks.py` |
| Every query on owned data filters by workspace | `docs/BACKEND_DATABASE_SCHEMA.md` |
| Only the system admin or the operator can loosen a guard for the whole installation | `controllers/console/system.py`, `docker/.env.example` |

### What to check when you add something

| When you add | Also do |
|---|---|
| A field for an address | Use `OutboundHttp`. If the form has a secret, mark the field with `is_address`, or call `same_address` |
| A client library that makes its own requests | Give it our guarded client, or replace the part that fetches |
| A file type | Decide the largest size after unpacking, and test one file above it |
| A route with a body | Keep the default limit, or state one and add it to the test |
| Heavy work inside the API | Limit how many run at once |
| A background task | Decide what happens when its worker dies in the middle |
| A public page or webhook | Assume its address leaks: limit its rate and what it can answer |

### Tests to run

```bash
# in api/
uv run pytest tests/unit/libs/test_outbound_http.py tests/unit/adapters/test_jwks_fetching.py tests/unit/test_request_size.py
uv run pytest tests/unit/services/files tests/unit/services/providers tests/unit/services/http_credentials
```

## Checklist for any project

**Addresses.** Your server sits inside your network, so it can reach what a visitor cannot.

- [ ] Resolve the name, check the resulting IP, and connect to that IP. A list of forbidden words such as `localhost` is not enough.
- [ ] Refuse private, loopback, link-local, and cloud metadata (`169.254.169.254`) addresses, and unusual ports.
- [ ] Do not follow redirects, or check every hop.
- [ ] Limit the time of the whole request and the size of the answer. A public address can be hostile too.
- [ ] Give the same error for "refused" whether or not something is there.

**Sizes.** What is cheap to send can be expensive to process.

- [ ] Limit the body before reading it, also when `Content-Length` is missing.
- [ ] Check limits before the expensive step, not after.
- [ ] Limit what a compressed file unpacks to: ZIP, DOCX, XLSX, gzip, images.
- [ ] Limit time as well as size: cost can follow the number of items instead of the bytes.
- [ ] Set a memory limit for every container.

**Secrets.** Masking hides a secret from the eye, not from use.

- [ ] Encrypt at rest, and never return the full value.
- [ ] Ask for the secret again when the place it is sent to changes, on **Save** and on **Test connection**.
- [ ] Compare with the stored address, so changing it in several steps gives no way around.
- [ ] Keep secrets out of logs, errors, and URLs.

**People and data.**

- [ ] Filter by tenant inside the query, and test with two tenants.
- [ ] Take identity from a verified token, never from the request body.
- [ ] Limit attempts by account, and by IP only where the forwarded address can be trusted.

**Running it.**

- [ ] Publish only the ports people need. Docker opens a published port to every network unless it is bound to `127.0.0.1`.
- [ ] Decide what happens to a job that kills its worker.
- [ ] Assume one layer fails, and have another behind it.

**Handling a flaw.**

- [ ] Reproduce it on your own machine first, with limits on time and memory.
- [ ] Look for the same pattern elsewhere before fixing one place.
- [ ] Keep the details private until the fix is running, for example in a draft security advisory.
- [ ] Turn the reproduction into a test with small numbers.

## Sources

| Source | What we took |
|---|---|
| [OWASP API Security, API4:2023](https://api-security.owasp.org/editions/2023/en/0xa4-unrestricted-resource-consumption) | Limits on memory, payloads, and uploads |
| [Docker: port publishing](https://docs.docker.com/engine/network/port-publishing/), [resource constraints](https://docs.docker.com/engine/containers/resource_constraints/) | Local ports, memory limits |
| [nginx: `client_max_body_size`](https://nginx.org/en/docs/http/ngx_http_core_module.html) | 1 MB as the default for a body |
| [n8n](https://github.com/n8n-io/n8n) (read in its source) | Checking the unpacked size of Office files, key sets over https only |
| [GitLab issue 383113](https://gitlab.com/gitlab-org/gitlab/-/issues/383113) | Resetting a secret when its URL changes |
| `ssrfguard`, PyJWT, Celery, and FastAPI (read in their source) | What each one already covers, and what it does not |

**Our own choices:** the numbers of the limits for Office files, giving up after two lost workers, and which form fields count as an address.
