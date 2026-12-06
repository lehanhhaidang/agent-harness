# P2-02: Signing keys, role mapping, and dry-run token inspector

## 1. Goal

Add per-deployment static `ES256` signing keys (`deployment_signing_keys`), normalized role-claim extraction (supporting flat URI claims, nested dot paths, strings, integers, and lists), `Direct` vs `Explicit` role mapping (`deployment_role_mappings`), composite host-token verification (static keys in memory first, `jwks_url` fallback), console management endpoints, and the dry-run token inspector `POST /console/api/deployments/{deployment_id}/verify-token` ([P2 step 2](../phases/P2.md#2-signing-keys-role-mapping-and-dry-run-token-inspector)).

## 2. Behavior

Sources: `kid`-tagged signing keys for zero-downtime rotation from Zendesk Messaging and Supabase Auth (`GoTrue`); rejecting private JWK parameters (`"d"`, `"k"`, …) with `422` and verifying `P-256` curve points via `cryptography` per Keycloak (`private_key_jwt`), Ory Hydra, RFC 7517 §9.2, and RFC 7518 §3.4; key deduplication via RFC 7638 JWK SHA-256 thumbprint; mandatory `kid` header in JWTs to prevent silent key-rotation breakage per Supabase Auth, Zendesk Messaging, and PyJWT (`#737`, `#1072`), passing the raw `EllipticCurvePublicKey` (`jwk.key`) into `jwt.decode` per CVE-2026-48523; two-step flat-then-nested claim lookup addressing Metabase's flat-claim limitation for Keycloak (`realm_access.roles`), Supabase (`app_metadata.roles`), and Auth0 (`https://acme.example/roles`); separated `direct` vs `explicit` role matching modeled on Metabase's Automatic vs Manual JWT group mapping; dry-run token diagnostics modeled on Intercom's pre-enforcement identity check and Auth0's token debugger.

### Normal path

1. **Registering a static `ES256` signing key and inspecting deployment auth settings**
   - *Input:* Admin calls `POST /console/api/deployments/{deployment_id}/signing-keys` with:
     ```json
     {
       "label": "Production web",
       "public_jwk": {
         "kty": "EC",
         "crv": "P-256",
         "x": "<base64url-32-bytes>",
         "y": "<base64url-32-bytes>",
         "ext": true,
         "key_ops": ["verify"]
       }
     }
     ```
   - *Result:* Server validates the `P-256` curve coordinates, computes `jwk_thumbprint` per RFC 7638 (`SHA-256` over `{"crv","kty","x","y"}`), generates `kid = "key_<12 lowercase alphanumeric chars>"` (or preserves an imported `"kid"` matching `^[A-Za-z0-9._-]{1,64}$`), and stores the canonical public JWK `{"kty": "EC", "crv": "P-256", "x": ..., "y": ..., "use": "sig", "alg": "ES256", "kid": ...}` in `deployment_signing_keys`. Responds `201 Created` with `{ "id", "kid", "label", "jwk_thumbprint", "public_jwk", "created_at" }`. `GET /console/api/apps/{app_id}/deployments` lists the app's deployments with `signing_keys`, `role_match_mode`, and `role_mappings`. `GET /widget/api/apps/{app_code}` returns `host_sign_in = true` whenever the deployment has at least one static signing key or a configured `jwks_url`.

2. **Zero-downtime key rotation and composite verification (static keys first, `jwks_url` fallback)**
   - *Input:* Deployment `D` has two static signing keys `K1` (`kid = "key_aaa111bbb222"`) and `K2` (`kid = "key_ccc333ddd444"`), plus `jwks_url` serving `K3` (`kid = "oidc-2026"`). Host tokens `T1` (`K1`), `T2` (`K2`), and `T3` (`K3`) are exchanged at `POST /widget/api/session`. Admin then deletes `K1` via `DELETE /console/api/deployments/{deployment_id}/signing-keys/{K1.id}` (`204 No Content`).
   - *Result:* While both static keys exist, `T1` and `T2` verify in memory without contacting `jwks_url`, and `T3` falls back to `jwks_url` because `"oidc-2026"` is not among `D`'s static keys. Once `K1` is deleted, `T2` and `T3` continue to succeed and `T1` fails immediately with `401` (`invalid_host_token`).

3. **Claim extraction (flat URI keys and nested dot paths) and value normalization**
   - *Input:* App has roles `vip` and `2`.
     - Flat string/mixed list (`roles_claim = "roles"`): payload has `"roles": ["  VIP ", 2, true, null]` or `"roles": 2` or `"roles": "VIP, unknown"`.
     - Flat URI key containing dots (`roles_claim = "https://acme.example/roles"`): payload has `{"https://acme.example/roles": ["VIP"]}`.
     - Nested object path (`roles_claim = "realm_access.roles"`): payload has `{"realm_access": {"roles": ["VIP"]}}`.
   - *Result:* Lookup checks for an exact top-level key `payload[roles_claim]` first, and only traverses `.`-separated nested dicts when no top-level key matches. Strings split on commas/whitespace when scalar (`"VIP, unknown"` → `("vip", "unknown")`) and trim/lowercase when inside a list (`"  VIP "` → `"vip"`, `"Support Agent"` → `"support agent"`); integers (excluding `bool`) convert with `str(x)` (`2` → `"2"`). Under `role_match_mode = "direct"`, normalized claim values match normalized `app_roles.name` values in claim order without duplicates.

4. **Explicit role mapping (`role_match_mode = "explicit"`) without implicit name fallback**
   - *Input:* App has roles `admin` (`id = R_admin`) and `employee` (`id = R_emp`). Admin calls `PUT /console/api/deployments/{deployment_id}/role-mapping` with:
     ```json
     {
       "role_match_mode": "explicit",
       "mappings": [
         { "external_role": "  Role_Staff ", "role_id": "<R_emp>" },
         { "external_role": "10", "role_id": "<R_emp>" }
       ]
     }
     ```
     Host sends a valid JWT with `"roles": ["admin", "ROLE_STAFF"]`.
   - *Result:* `PUT` normalizes `external_role` (`"role_staff"`, `"10"`) and stores the rows in `deployment_role_mappings`. During admission, `"ROLE_STAFF"` maps to `employee` (`R_emp`), while `"admin"` is ignored even though the app has a role named `"admin"`. If a second user sends `"roles": ["admin"]` only, admission fails with `403` (`no_allowed_role`). Deleting `R_emp` from the app cascades to its `deployment_role_mappings` rows (`ON DELETE CASCADE`).

5. **Dry-run token inspection (`POST /console/api/deployments/{deployment_id}/verify-token`)**
   - *Input:* Admin posts `{ "token": "<jwt>" }` for deployment `D`.
   - *Result:* Runs entirely in memory (never inserts/updates `end_users` and never issues a widget session token), ignores untrusted `jku`/`x5u` headers, and returns `200 OK` with a structured diagnostic report:
     - When valid and at least one role resolves: `valid = true`, `failure_reason = null`, `header = {"alg": "ES256", "kid": "..."}`, `key_source = "signing_key" | "jwks_url"`, `subject = "u-1"`, `expires_in_seconds` (int), `issuer_ok = true`, `audience_ok = true`, `attributes = {"name": ..., "email": ...}`, `raw_roles = ["..."]`, `matched_roles = [{"id": "...", "name": "vip", "prompt_published": false}]`, `unmatched_roles = ["..."]`.
     - When cryptographic signature verification succeeds on an expired or mis-targeted sample token (for example expired 5 minutes ago while roles still map): `valid = false`, `failure_reason` names the first failing check (`expired`, `wrong_issuer`, `wrong_audience`, `missing_subject`, or `no_allowed_role`), while `subject`, `expires_in_seconds`, `issuer_ok`, `audience_ok`, `raw_roles`, `matched_roles` (with `prompt_published`), and `unmatched_roles` are still populated in the same response so the admin can diagnose everything in one pass.

### Edge cases and errors

6. **Private key material, non-`P-256` key, or invalid curve coordinates in `public_jwk`**
   - *Input:* Admin posts a `public_jwk` containing `"d"` (or `"k"`, `"p"`, `"q"`, `"key_ops": ["sign"]`), or `kty != "EC"`, `crv != "P-256"`, `alg == "ES384"`, `use == "enc"`, or `(x, y)` coordinates not on `secp256r1`.
   - *Result:* Rejected with `422` and error code `invalid_signing_key` (never stripped silently).

7. **Duplicate public key, duplicate `kid`, or exceeding max active keys on a deployment**
   - *Input:* Admin posts the same `(x, y)` keypair a second time on deployment `D`, or an imported `"kid"` already present on `D`, or adds a `(DEPLOYMENT_MAX_SIGNING_KEYS + 1)`-th key.
   - *Result:* Duplicate `jwk_thumbprint` or `kid` on the same deployment fails with `409` (`signing_key_conflict`). Exceeding `DEPLOYMENT_MAX_SIGNING_KEYS` fails with `422` (`signing_key_limit_reached`).

8. **Missing `kid`, wrong algorithm, or static-key signature mismatch**
   - *Input:* A JWT omits `kid`, sets `alg = "HS256"` / `"none"`, or sets `kid = K1.kid` (a static signing key on `D`) while signed by a different private key even though `D` also configures `jwks_url`.
   - *Result:* Admission rejects immediately in memory with `401` (`invalid_host_token`) without querying `jwks_url`. In `verify-token`, returns `valid = false` with `failure_reason` set to `"malformed_token"`, `"wrong_algorithm"`, `"missing_kid"`, `"unknown_kid"`, `"invalid_signature"`, or `"host_auth_not_configured"`, with claim/role fields empty whenever signature verification did not pass.

9. **Invalid role mapping payload**
   - *Input:* Admin calls `PUT /console/api/deployments/{deployment_id}/role-mapping` with a blank `external_role`, duplicate normalized `external_role` entries (`"VIP"` and `" vip "`), or a `role_id` belonging to another app/workspace.
   - *Result:* Blank or duplicate `external_role` fails with `422` (`invalid_role_mapping`); unknown or cross-app `role_id` fails with `422` (`unknown_roles`).

## 3. Access and limits

- **Console endpoints (`/console/api/apps/{app_id}/deployments`, `/console/api/deployments/{deployment_id}/*`):** Require `AdminCaller` (`owner` or `admin`) scoped to `caller.workspace_id`. Unknown or cross-workspace `app_id`, `deployment_id`, or `key_id` returns `404` (`app_not_found`, `deployment_not_found`, `signing_key_not_found`).
- **Widget endpoints (`/widget/api/*`):** Public embed lookup and host-token session admission read only `enabled == true` `widget` deployments.
- **Suggested defaults and bounds:**
  - `DEPLOYMENT_MAX_SIGNING_KEYS`: operator ceiling in `AuthSettings`, suggested default `5` active keys per deployment.
  - `deployments.roles_claim`: widened from `64` to `255` characters to accommodate namespaced OIDC claim URIs (`https://…/roles`), non-empty.
  - `deployment_signing_keys.label`: 1–128 characters.
  - `deployment_signing_keys.kid`: 1–64 characters matching `^[A-Za-z0-9._-]+$`, unique per deployment; auto-generated as `key_<12 lowercase alphanumeric chars>` when omitted.
  - `deployment_role_mappings`: at most 100 entries per deployment; `external_role` 1–128 characters after `.strip().lower()`, unique per deployment.

## 4. Not in this step

- Creating, updating, or deleting multiple deployments from the console (`console` deployment in Step 3, `standalone` in Step 4, `api` in Step 5, full Deployments Admin UI, Web Crypto browser keygen dialog, and **Copy prompt for AI** in Step 7).
- Rate limiting on `POST /widget/api/session` or console endpoints (Step 6).
- Routing `jwks_url` fetches through `OutboundHttp` instead of `PyJWKClient` (listed under Later in `P2.md`).

## 5. Open questions

None.
