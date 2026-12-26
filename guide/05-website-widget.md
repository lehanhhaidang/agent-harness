# Putting the Chat on Your Website (Widget)

A widget deployment adds a chat window to your website. It can serve **anonymous visitors**, **signed-in users** of your website, or both. You set it up in the agent's **Deployments**: click **Add deployment → Widget** (one per website), then **Manage** on its card.

## Before you start

- The agent has a model and a **published** prompt (see [03-agents-and-prompts.md](03-agents-and-prompts.md)).
- You know your website's address, for example `https://www.example.com`.

## Option A: anonymous visitors

Use this for public pages where visitors do not sign in, such as a help center or a landing page.

1. **Setup** tab: add your website's origin to **Allowed origins**, one per line, for example `https://www.example.com`. Make sure **Turned on** is on.
2. **Identity** tab: turn on **Allow anonymous visitors**.
3. **Connect** tab: copy the **Website (HTML)** code and give it to whoever edits your website. It already contains your **Agent code** and **Site key**.

Anonymous visitors get everything the agent has, so attach only public knowledge to an agent that admits them.

## Adding the code to the website

*For your website's developer.* Paste the code from the **Connect** tab into the page's HTML. It looks like this:

```html
<script src="https://chat.example.com/embed.js"></script>
<script>
  const chat = HarnessChat.init({
    appCode: "6u71KdafzPrT",
    siteKey: "pk_...",                                              // anonymous visitors
    getHostToken: () => fetch("/chat-token").then((r) => r.text()), // signed-in users
  });
</script>
```

- Without other options, a chat button floats in the bottom-right corner. Add `container: document.getElementById("chat")` to place the chat inside an element instead.
- `theme: { "--color-primary": "#0a7" }` changes colors and corner radius (`--color-*` and `--radius-*` values only).
- In a single-page app, call `chat.destroy()` when the user signs out or leaves the page.
- When both `siteKey` and `getHostToken` are given, the widget uses `getHostToken` (signed-in mode).

In the chat window, `Enter` sends, `Shift+Enter` adds a new line, **Stop** cancels an answer, **New chat** starts over, and **History** reopens past conversations if the deployment allows it.

## Option B: signed-in users

Use this when your website has its own sign-in and you want the chat to know who the user is: their history follows them, and the prompt can use their name.

How it works: your website's server tells Agent Harness who the user is with a short-lived signed token (an ES256 JWT). Agent Harness checks the signature and reads the user's id from it. Users can never change who they are in the chat.

Everyone admitted gets the same prompt, knowledge, and tools. When staff and customers need different answers or documents, use a separate agent and widget for each. See [09-access-and-security.md](09-access-and-security.md).

### Steps in the Admin UI

1. **Setup** tab: add your website's origin to **Allowed origins**.
2. **Keys** tab: click **Generate key pair**. Your browser creates the keys; only the public key is saved in Agent Harness. Copy or **Download .pem** for the **private key** and its **Key ID (kid)** right away, give them to your developer, then click **I stored it**. The private key is shown only once.
   - If your company already has keys published at a JWKS URL, you can instead add a public key with **Add public key**, or enter the **JWKS URL** on the **Identity** tab. It must be a public `https` address. An address inside a private network works only when the operator of this server allows that network.
3. **Identity** tab: under **Host sign-in (JWT)**, optionally set **Issuer** and **Audience**. When set, tokens must carry the same values.
4. **Connect** tab: copy **User token (Node.js)** or **User token (Python)** for your developer, or use **Copy prompt for AI** to brief a coding assistant. The brief contains no secrets.
5. Before going live, paste a real token into the **Token Inspector** on the **Connect** tab and click **Check**. It shows whether the token would be admitted, the claims it carries, and, if not, why. Nothing is stored.

### What the developer builds

*For your website's developer.*

- Keep the private key on the server, for example in the `HARNESS_SIGNING_KEY` environment variable.
- Add an endpoint (for example `/chat-token`) that returns a token for the signed-in user, and pass it to `getHostToken`.
- The token header has `alg: "ES256"` and the `kid`. Its claims:
  - `sub` (required): the user's id in your system. It becomes `{{user.id}}`.
  - `exp` (required): a short expiry.
  - `iss` and `aud`: required when **Issuer** and **Audience** are set.
  - Optional `name` and `email`, which become `{{user.name}}` and `{{user.email}}`.

## The site key

The **Site key** (`pk_…`) on the **Keys** tab is public: it only identifies the widget for anonymous visitors on allowed origins. **Rotate site key** issues a new one; pages that still use the old key stop admitting anonymous visitors until they are updated.

## Appearance

The **Appearance** section of a widget or standalone page changes how the chat looks. Changes apply at once to every embedded or standalone chat, and **Live preview** shows them as you edit.

- **Theme:** Auto (follows the visitor's system), Light, or Dark.
- **Accent color** and **Corner radius**.
- **Header title** and **Subtitle**.
- **Welcome message:** the first text visitors see.
- **Starter prompts:** up to 4 quick questions, one per line, shown while the chat is empty.
- Widget only: **Launcher style** (a pill with a label, or an icon), **Launcher label**, and **Position** (bottom right or left).
- **Reset defaults** puts everything back.
