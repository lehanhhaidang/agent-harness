# Widget embedding

How a host page embeds the chat widget and how the two talk. Design background: [component 1](../design/components/01-chat-and-embedding.md).

## Host page

```html
<script src="https://chat.example.com/embed.js"></script>
<script>
  BesoChat.init({
    appCode: "6u71KdafzPrT",          // from the Admin UI
    siteKey: "pk_…",                  // anonymous visitors (optional)
    getHostToken: () => fetch("/chat-token").then((r) => r.text()), // signed-in visitors (optional)
    theme: { "--color-primary": "#0a7" },                           // optional
  });
</script>
```

- `getHostToken` returns a short-lived ES256 JWT signed by the host backend with the app's issuer, audience, and roles claim. The loader calls it again whenever the widget needs a new token. The signing key never leaves the host backend.
- Without `container`, the loader adds a floating button that opens the chat panel. With `container`, the iframe fills that element.
- `theme` accepts only `--color-*` and `--radius-*` variables with plain values; others are dropped.

## Pieces

| Piece | Where | Role |
|---|---|---|
| Loader | `web/public/embed.js` | Creates the iframe at `/chat/<app code>` and runs the handshake. |
| Widget page | `web/src/app/(widget)/chat/[appCode]` | The chat UI inside the iframe (`features/chat-widget`). |
| Embed policy | `web/src/proxy.ts` | Sets `Content-Security-Policy: frame-ancestors <allowed origins>` on widget pages. |
| Embed settings | `GET /widget/api/apps/{app_code}` | Public: allowed origins and which sign-in paths the app offers. |
| Dev host page | `docker/devhost/` | Test host for local development (`docker compose --profile dev up`). |

## Origin checks

1. **Framing.** The widget page's `frame-ancestors` lists only the app's allowed origins (`'none'` when there are none or the app is unknown). The browser refuses to render the widget anywhere else.
2. **Messages.** Both sides check every message: the loader accepts only messages from the iframe's window on the harness origin; the widget accepts only messages from its parent window on an allowed origin. Both send with an explicit `targetOrigin`, never `"*"`, accept only allowlisted types, and validate payloads.
3. **Anonymous admission.** The widget sends the host origin it saw in the handshake with `POST /widget/api/session/anonymous`; the API refuses origins that are not allowed (`origin_not_allowed`). The site key is public, so this check together with the framing policy keeps it from working on other sites' embeds. A script calling the API directly can claim any origin; anonymous access is for public content only.

## Messages

Every type starts with `beso:`. (The loader also answers to `HarnessChat`, its name before the project was renamed.)

| Type | Direction | Payload |
|---|---|---|
| `init` | host → widget | `siteKey` (string or null), `signedIn` (boolean), `theme` (object) |
| `ready` | widget → host | — |
| `token-request` | widget → host | `requestId` |
| `token` | host → widget | `requestId`, `hostToken` (string or null) |
| `close` | widget → host | — |

- The loader repeats `init` until the widget answers `ready` (the widget's listener may start after the iframe's `load` event), for up to 15 seconds.
- The widget asks for a host token with `token-request` when it starts a session for a signed-in visitor and when it renews the session before the widget token expires.

## Session

- Signed-in visitor: the widget gets a host token through the loader and exchanges it at `POST /widget/api/session`.
- Anonymous visitor: the widget exchanges the site key, a random id kept in the iframe's `localStorage`, and the host origin at `POST /widget/api/session/anonymous`.
- Either way it receives a widget token, sent as `Authorization: Bearer` on the chat API and renewed a minute before it expires. A `401` on a chat request renews it once.
- The chat stream follows [CHAT_STREAMING.md](CHAT_STREAMING.md): the widget skips `ping`, ignores unknown event types, resumes a dropped stream with `Last-Event-ID`, and reads `GET /widget/api/runs/{run_id}` when the stream is gone.
