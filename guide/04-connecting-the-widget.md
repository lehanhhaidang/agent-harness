# Connecting the Widget (Anonymous and Role-Based JWT)

Beso Harness embeds into any website using a small `<script>` tag that loads the chat UI inside a secure cross-origin iframe. You can allow **anonymous visitors** (using a public `siteKey`), **signed-in users with roles** (using a host-signed ES256 JWT), or both.

## 1. Basic Embed Code

Paste this snippet into your website's HTML:

```html
<script src="https://chat.example.com/embed.js"></script>
<script>
  const chat = BesoChat.init({
    appCode: "6u71KdafzPrT",                                        // From the widget deployment → Keys
    siteKey: "pk_...",                                              // Optional: for anonymous visitors
    getHostToken: () => fetch("/chat-token").then((r) => r.text()), // Optional: for signed-in users
    theme: { "--color-primary": "#0a7" },                           // Optional: CSS variables
    // container: document.getElementById("my-chat-box"),           // Optional: embed inline instead of floating button
  });
</script>
```

*(Note: `HarnessChat.init(...)` also works as a legacy alias.)*

- **Floating vs. Inline:** Without `container`, a floating chat button appears in the bottom-right corner. With `container`, the chat fills that element.
- **Unmounting (`chat.destroy()`):** Call `chat.destroy()` when navigating away or signing a user out in a single-page app to cleanly remove the iframe and listeners.
- **Theming:** `theme` accepts `--color-*` and `--radius-*` CSS variables; other keys are ignored.
- **Widget Controls:** Inside the chat window, `Enter` sends a message, `Shift+Enter` inserts a new line, **Stop** cancels a streaming response, and **New chat** starts a fresh conversation.

## 2. Mode A: Anonymous Visitors (`siteKey`)

Use this mode for public landing pages or help centers where visitors do not sign in.

1. In the Admin UI, open your **App → Deployments** and **Manage** its widget (or **Add deployment → Widget** for another site):
   - On **Setup**, add your website's exact origin (e.g., `https://www.example.com` or `http://localhost:8080`) to **Allowed origins**, and turn the deployment on.
   - Create a role (e.g., `guest`) and **publish** a prompt for it.
   - On **Identity & roles**, turn on **Allow anonymous visitors** and select `guest` as the anonymous role.
   - On **Connect**, copy the ready-made HTML snippet (the **Keys** tab also shows the code and **Site key** `pk_...`).
2. Pass `appCode` and `siteKey` to `BesoChat.init(...)` (without `getHostToken`).
3. **How it stays safe:**
   - The browser refuses to load the widget iframe on any site not listed in **Allowed origins**.
   - Beso Harness also checks the host origin when issuing the anonymous session.
   - Anonymous visitors only receive the single anonymous role you configured—they cannot claim any other role.

## 3. Mode B: Signed-In Users and Roles (Host-Signed ES256 JWT)

Use this mode when your website has logged-in users and you want each user's **role** to control which system prompt and which Knowledge Base documents they can access.

### How the Connection Works
1. **Your backend** signs a short-lived **ES256** JWT with your private key (your private key never leaves your server) and exposes the corresponding public key at a **JWKS URL**.
2. **Your frontend** passes `getHostToken` to `BesoChat.init(...)`, which fetches that short-lived JWT from your backend whenever the widget starts or renews a session.
3. **Beso Harness** fetches your public key from the **JWKS URL**, verifies the ES256 signature, checks `exp`, `iss`, `aud`, and `kid`, and reads the user's roles from the configured **Roles claim** (default `roles`).

### Required JWT Claims
Your host-signed ES256 JWT should include:
- Header: `alg: "ES256"`, `kid: "<key id matching your JWKS>"`
- Payload:
  - `iss`: Must match **Issuer** in the Admin UI
  - `aud`: Must match **Audience** in the Admin UI
  - `exp`: Short expiration timestamp
  - `sub`: Unique user ID in your system (mapped to `{{user.id}}`)
  - `roles` (or your custom **Roles claim**): List of role names (e.g., `["hr"]` or `["sales", "staff"]`)
  - Optional: `name` (`{{user.name}}`), `email` (`{{user.email}}`)

### Admin UI Setup for JWT Mode
1. Open your **App → Deployments** and **Manage** the widget.
2. On **Setup**, add your website's origin to **Allowed origins**.
3. On **Keys**, click **Generate key pair**: your browser creates an ES256 key pair, keeps only the public key on Beso Harness, and shows the private key **once** for your server's `BESO_SIGNING_KEY` environment variable, with its `kid`. You can also paste a public key you already have. With a signing key you do not need a JWKS URL.
4. Or, if your identity provider already serves keys, on **Identity & roles → Host sign-in (JWT)**:
   - **JWKS URL:** The URL where the **API container** can reach your public keys. *(If testing with `devhost` inside Docker Compose, use `http://devhost:8080/.well-known/jwks.json`, not `localhost:8080`.)*
   - **Issuer:** Exact `iss` string in your JWTs.
   - **Audience:** Exact `aud` string in your JWTs.
   - **Roles claim:** Claim name containing the role list (default `roles`).
5. Under **Roles & prompts**, create matching role names (e.g., `hr`, `sales`) and **publish** a prompt for each.
   - Any role name in the JWT that does not exist on the app is ignored.
   - If none of the user's JWT roles match a role on the app, access is denied (`Your account cannot use this chat`).
   - If a user holds multiple matching roles, **all** of them count for reading Knowledge Bases, while the system prompt and model come from their first matching role.

6. On **Identity & roles → Role mapping**, keep **Direct** (role names in the token match app role names) or choose **Explicit** to translate token values to app roles; with Explicit, unmapped values are ignored.
7. On **Connect**, copy the Node.js or Python snippet that signs tokens, or **Copy prompt for AI** to brief a coding assistant (it contains no secrets). Paste a token into the **Token Inspector** to see how the deployment reads it before going live.

> **Priority rule:** If `BesoChat.init()` is given both `getHostToken` and `siteKey`, the widget always uses `getHostToken` (signed-in JWT mode).

## 4. Testing Both Modes with `devhost`

If you started Docker Compose with `--profile dev`, a built-in test host page runs at `http://localhost:8080`:

1. Add `http://localhost:8080` to your app's **Allowed origins**.
2. For JWT mode, set **JWKS URL** to `http://devhost:8080/.well-known/jwks.json`, **Issuer** to `http://localhost:8080`, and **Audience** to `agent-harness`.
3. Open `http://localhost:8080`, enter your **App code** (and **Site key** for anonymous), choose **Anonymous** or **Signed in (host JWT)** (entering `sub`, comma-separated `roles`, and `name`), and click **Embed the chat**.
4. You can also open directly via URL parameters:
   - Anonymous: `http://localhost:8080/?app=APP_CODE&site_key=pk_...&mode=anonymous`
   - Signed-in JWT: `http://localhost:8080/?app=APP_CODE&mode=user&sub=user-42&roles=hr&name=Lan`
5. **Tip:** Every time the `devhost` container restarts, it generates a new signing keypair—reload the `devhost` page so the widget requests a fresh token. To verify that origin blocking works, open `http://127.0.0.1:8080/...` instead of `localhost`: the chat frame will stay blank.
