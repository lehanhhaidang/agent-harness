# P2-08: Admin UI restructure, app readiness, and the Deployments UI

## 1. Goal

Rebuild the Admin UI so that dependent steps read as one flow:
- a workspace sidebar, and a sidebar inside each app;
- an app Overview with a readiness check that says what still blocks a working chat;
- a Deployments section where every channel of an app is a card with fixed tabs.

The Deployments section manages any number of `widget`, `standalone`, and `api` deployments, plus the app's `console` deployment. It covers:
- browser-generated signing keys and the Token Inspector;
- API keys and rate limits;
- code snippets and **Copy prompt for AI**.

Widget settings move off the app's General page. The small fixes from the Admin UI flow review ship with this step ([P2 step 8](../phases/P2.md#8-admin-ui-and-ai-integration-guide)).

## 2. Behavior

Sources:
- **Navigation inside an app and the Build → Test → Deploy order:**
  - Intercom Fin's Train/Test/Deploy/Analyze stages;
  - Vercel's project with tabs and per-deployment URLs;
  - Chatbase's per-agent tabs, and its channels as cards with Setup and Manage buttons;
  - the reference platform's app sidebar (`web/app/(commonLayout)/app/(appDetailLayout)/[appId]/`).

  Read and summarized in `notes/ui-ux-flow.md` §3.
- **Readiness statuses** (`done`, `missing`, `blocked`, `warning`) with a fix link per item: Stripe's TaskList statuses. The checks themselves are our own choice.
- **Browser key generation:** MDN.
  - [EcKeyGenParams](https://developer.mozilla.org/en-US/docs/Web/API/EcKeyGenParams) lists `P-256`.
  - [importKey's supported formats](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/importKey) cover EC private keys in PKCS #8 and JWK, and EC public keys in JWK.
  - [exportKey](https://developer.mozilla.org/en-US/docs/Web/API/SubtleCrypto/exportKey) shows a PKCS #8 export wrapped as PEM.
  - [Secure contexts](https://developer.mozilla.org/en-US/docs/Web/Security/Defenses/Secure_Contexts): Web Crypto is limited to them, and `http://localhost` and loopback addresses count as secure.
- **Settled with the owner on 2026-12-08:**
  - tabs inside the app;
  - several deployments of one kind, which can be added and removed;
  - widget settings moved to the widget deployment;
  - the frontend rebuilt following the UI review.

  The review's Playground, Home checklist, and role × knowledge matrix stay for later.

### A. Navigation

1. **Workspace sidebar**
   - *Input:* An owner or admin opens any Admin UI page.
   - *Result:* A left sidebar replaces the top bar, with entries in this order: **Apps**, **Knowledge**, **Model providers**, **Members**. The theme, language, and sign-out controls move to its footer. Members (P2-07) still go to `/my-chats`.

2. **App sidebar**
   - *Input:* Admin opens `/apps/{app_id}`.
   - *Result:*
     - The app has its own sidebar, with these routes:

       | Entry | Route |
       |---|---|
       | Overview | `/apps/{id}` |
       | Roles & prompts | `/apps/{id}/roles` |
       | Model | `/apps/{id}/model` |
       | Knowledge | `/apps/{id}/knowledge` |
       | Deployments | `/apps/{id}/deployments` |
       | Usage | `/apps/{id}/usage` |
       | Settings | `/apps/{id}/settings` (name and delete) |

     - The panels of today's single app page move to these routes unchanged, except the widget panel (example 7).
     - Creating an app opens its Overview.

### B. Readiness

3. **Readiness endpoint**
   - *Input:* `GET /console/api/apps/{app_id}/readiness`.
   - *Result:* `200` with `{ "ready": bool, "checks": [...] }`.
     - Each check has `{ "code", "status", "subject": { "kind", "id", "name" }, "fix": "<route>" }`. `status` is one of `done`, `missing`, `blocked`, or `warning`; `kind` is `app`, `role`, `knowledge_base`, or `deployment`.
     - `ready` is false when any check is `missing` or `blocked`.
     - The checks:

       | Code | Status when it fails | Meaning |
       |---|---|---|
       | `model_missing` | `missing` | A role has no effective model (role model, else app model), or its provider is not configured. |
       | `role_prompt_unpublished` | `blocked` | A role used by an enabled deployment has no published prompt (`warning` when no deployment uses it). |
       | `knowledge_no_reader` | `warning` | An attached knowledge base is readable by no role of this app. |
       | `knowledge_not_indexed` | `warning` | An attached knowledge base has no indexed document. |
       | `deployment_role_unready` | `blocked` | An enabled deployment maps to a role that fails `role_prompt_unpublished` or `model_missing`. |
       | `widget_no_entry` | `blocked` | An enabled widget has neither anonymous access with an allowed origin nor host sign-in (signing key or JWKS URL). |
       | `no_deployment` | `missing` | The app has no enabled deployment. |
       | `console_replaced` | `warning` | The app's console deployment is turned off because another app's is active. |

     - These checks read the same data the worker uses to refuse a run with `not_configured`, so the panel and the error agree.

4. **Overview and badges**
   - *Input:* Admin opens an app's Overview or the app list.
   - *Result:*
     - Overview shows the checks grouped by Model, Roles, Knowledge, and Deployments. Each failing check has a button that opens its `fix` route.
     - The app list shows a badge, "Ready" or "N to fix", and the number of enabled deployments.
     - Every page inside the app shows the same badge in its header.

### C. Deployments

5. **Deployment cards**
   - *Input:* Admin opens `/apps/{id}/deployments`.
   - *Result:*
     - One card per deployment, showing:
       - kind and name;
       - an on/off switch;
       - a one-line summary, such as "2 origins · anonymous → guest", "/s/ab12… · Private", "3 keys", or "Active as the Admin UI assistant";
       - its readiness checks;
       - a **Manage** button, plus **Open** for standalone pages.
     - An **Add deployment** card offers Widget, Standalone page, and API, each with a one-line "use it when…".
     - The console card is shown when the app has one, with **Set up** when it has none.

6. **Generic deployment endpoints** (new)
   - `POST /console/api/apps/{app_id}/deployments` with `{ "kind": "widget" | "standalone" | "api", "name" }` creates a disabled deployment with defaults and returns `201` `DeploymentResponse`. A widget also gets a generated `site_key`.
   - `PATCH /console/api/deployments/{id}` changes only the fields sent; the others keep their value. It accepts these settings by kind:

     | Kind | Settings |
     |---|---|
     | All | `name`, `enabled`, `history_enabled` |
     | `widget` | `allowed_origins`, `anonymous_enabled`, `anonymous_role_id`, `jwt_issuer`, `jwt_audience`, `jwks_url`, `roles_claim` |
     | `standalone` | `access_mode`, `anonymous_role_id`, and the owner, admin, and member role ids |
     | `api` | nothing more |

     - The rules of P2-01 to P2-07 apply. For example, enabling a public standalone page needs a visitor role.
   - `POST /console/api/deployments/{id}/site-key` rotates a widget's site key.
   - `DELETE /console/api/deployments/{id}` deletes a deployment with its conversations, keys, and mappings (`204`). The app's oldest widget deployment cannot be deleted (`422` `primary_deployment`), because `GET /console/api/apps` still reports its settings for older clients.
   - The `console` deployment keeps its own endpoint from P2-03.
   - The existing per-kind `PUT` endpoints from P2-03, P2-04, and P2-06 keep working on the primary deployment of each kind.

7. **Widget settings move**
   - *Input:* Admin opens the app's Settings or a widget's Manage page.
   - *Result:*
     - App settings no longer show origins, anonymous access, JWT, JWKS, history, or the site key.
     - Those settings live on the widget deployment's tabs.
     - `PUT /console/api/apps/{id}` still accepts them for older clients.

8. **Tabs of a deployment's Manage page** (the same frame for every kind; a tab that does not apply is hidden)
   - **Setup:** name, enabled, history, and the standalone access mode. A deletable deployment also has a delete button that asks for its name to confirm.
   - **Identity & roles:**
     - the anonymous or visitor role;
     - Direct or Explicit mapping, with the editor for `external_role → role`;
     - the workspace-role mapping of console and private pages.

     Every role picker shows the role's state ("staff — prompt not published") and warns when the choice fails readiness, without refusing it: the policy is the admin's.
   - **Keys:**
     - signing keys (list, delete, **Generate key pair**, **Add public key**) for `widget` and `api`;
     - API keys (list, create, revoke) for `api`;
     - the site key with **Rotate** for `widget`.
   - **Limits:** the five rate limits of P2-05 and P2-06, each showing its effective value and the operator ceiling.
   - **Connect:**
     - snippets, the Token Inspector, and **Copy prompt for AI**;
     - **Open page** for standalone pages;
     - the active/replaced state, with **Use this app**, for the console.

9. **Generate key pair** (widget and api)
   - *Input:* Admin clicks **Generate key pair**, enters a label, and confirms.
   - *Result:*
     - The browser calls `crypto.subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, ["sign", "verify"])`. It exports the public key as JWK and posts it to `POST /console/api/deployments/{id}/signing-keys` (P2-02).
     - It exports the private key as PKCS #8, wraps it as PEM (`-----BEGIN PRIVATE KEY-----`), and shows it once in a dialog with **Copy** and **Download .pem**, next to the generated `kid`.
     - The private key is never sent to the API and is gone when the dialog closes.
     - Outside a secure context, the button is disabled with an explanation: Web Crypto needs HTTPS or localhost.

10. **Token Inspector** (widget and api)
    - *Input:* Admin pastes a token on the Connect tab and clicks **Check**.
    - *Result:* The page calls `POST /console/api/deployments/{id}/verify-token` (P2-02) and shows, in one view:
      - the header, the key source, and the expiry countdown;
      - whether the issuer and audience match;
      - the claims;
      - the raw roles, the matched roles (each with its prompt state), and the unmatched roles;
      - the first failure reason, in words.

      The token stays in the browser's memory only.

11. **Snippets and Copy prompt for AI**
    - *Input:* Admin opens Connect on a deployment.
    - *Result:*
      - Snippets come with the deployment's values filled in:

        | Kind | Snippets |
        |---|---|
        | `widget` | HTML loader with `appCode` and `siteKey`; Node.js and Python code that signs a user token with the generated key (using `kid` and an env var name) |
        | `standalone` | the page URL |
        | `api` | curl, Node.js, and Python calls to `POST /v1/chat/messages`, in blocking and streaming modes |

      - **Copy prompt for AI** copies a ready prompt, in English or Vietnamese following the UI language. It contains:
        - the deployment's URL and code;
        - the `kid` and the env var name;
        - the claim rules (`roles_claim` and the role mode);
        - the existing app roles;
        - the token's lifetime, and calling `HarnessChat.destroy()` on sign-out.

        The prompt never contains a secret: no private key, no API key, and no site key.

### D. Smaller fixes from the review

12. **Role states everywhere**
    - The roles table gains two columns:
      - **Effective model**: "App model: gpt-4o-mini", or a warning when there is none.
      - **Used by**: the deployments that map the role.
    - Deleting a role lists the deployments it will affect before confirming.

13. **Knowledge in the app**
    - Each attached knowledge base shows "readable by: guest, staff", or a warning with a link to its role access when no role of this app can read it.

14. **Provider links**
    - Choosing a model whose provider is not configured shows "Connect provider →", linking to Model providers.

15. **Admin-facing errors**
    - When a chat in the Admin UI (the console assistant) ends with `not_configured`, it shows the readiness code and a link to fix it. End users keep the generic message.

### Edge cases and errors

16. **Deleting the last enabled deployment**
    - *Input:* Admin deletes or disables it.
    - *Result:* Allowed. Readiness shows `no_deployment`, and the Overview badge turns "1 to fix".

17. **Kind mismatch**
    - *Input:*
      - `PATCH /console/api/deployments/{id}` with fields that belong to another kind;
      - `POST /console/api/apps/{app_id}/deployments` with `kind: "console"`.
    - *Result:*
      - Fields of another kind are refused with `422` `invalid_deployment_settings`.
      - Creating a console deployment is refused with `422` `invalid_deployment_kind`: it is set up through its own endpoint.

18. **Members**
    - *Input:* A `member` calls the new endpoints.
    - *Result:* `403` `forbidden`, as for every admin endpoint (P2-07).

## 3. Access and limits

- **Who:** every new console endpoint needs an owner or admin of the workspace; another workspace's ids return `404`.
- **Readiness:** read-only, and computed on request; nothing is stored.
- **Suggested limit:** up to 20 deployments per app (operator setting `DEPLOYMENT_MAX_PER_APP`, `422` `deployment_limit_reached`).
- **Languages:** every new text is in English and Vietnamese, checked by the locale parity test.

## 4. Not in this step

- Playground (chat as a role, with draft prompts and a trace), the workspace Home checklist, and the role × knowledge matrix: these are the review's L2, L3, and M4, planned after P2.
- Choosing specific members for a page; email invitations.
- Renaming routes outside `/apps/{id}/…`.

## 5. Delivery

Four pull requests, in order. Each has its tests and keeps the app working.

| PR | Content |
|---|---|
| 8a | API: generic deployment create, update, and delete, the per-app limit, and the readiness endpoint |
| 8b | Web: workspace and app sidebars, the routes split, Overview with readiness, and badges |
| 8c | Web: Deployments cards and Manage tabs, key generation, Token Inspector, API keys, limits, snippets, and Copy prompt for AI; widget settings moved |
| 8d | Web: the smaller fixes 12 to 15, plus the guide updates |

## 6. Open questions

None. The scope above was settled with the owner on 2026-12-08.
