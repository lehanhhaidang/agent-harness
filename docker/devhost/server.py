"""Development host site: a test page that embeds the chat widget.

For local testing only. It plays the "other project" that embeds the harness:

- `GET /` is a page with a small form (app code, site key, visitor) that embeds
  the widget through the harness loader, as an anonymous visitor or as a
  signed-in user.
- `GET /token?sub=...&roles=a,b&name=...` signs a short-lived ES256 host token,
  as the host site's backend would. It signs any claims it is asked for, so it
  must never run anywhere but a developer machine.
- `GET /.well-known/jwks.json` serves the public key. Copy the key into the
  widget with **Add public key** in the Admin UI. The JWKS URL field also works
  (`http://devhost:8080/.well-known/jwks.json` inside docker compose), but only
  when `OUTBOUND_ALLOWED_NETWORKS` and `OUTBOUND_ALLOWED_PORTS` allow this
  private address and its port.

The key pair is created at startup, so tokens from an earlier run stop
verifying after a restart. Settings come from the environment:

- `HARNESS_URL`: where the browser loads the harness (default `http://localhost:3000`).
- `DEVHOST_ISSUER`, `DEVHOST_AUDIENCE`: the token's `iss` and `aud`, to match the app's JWT settings.
- `DEVHOST_PORT`: the port to listen on (default 8080).
"""

import html
import json
import os
import uuid
from datetime import UTC, datetime, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlencode, urlsplit

import jwt
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

HARNESS_URL = os.environ.get("HARNESS_URL", "http://localhost:3000").rstrip("/")
ISSUER = os.environ.get("DEVHOST_ISSUER", "http://localhost:8080")
AUDIENCE = os.environ.get("DEVHOST_AUDIENCE", "agent-harness")
PORT = int(os.environ.get("DEVHOST_PORT", "8080"))
TOKEN_SECONDS = 300

PRIVATE_KEY = ec.generate_private_key(ec.SECP256R1())
KEY_ID = f"devhost-{uuid.uuid4().hex[:8]}"


def jwks() -> dict:
    key = json.loads(ECAlgorithm.to_jwk(PRIVATE_KEY.public_key()))
    return {"keys": [key | {"kid": KEY_ID, "use": "sig", "alg": "ES256"}]}


def sign(subject: str, roles: list[str], name: str) -> str:
    now = datetime.now(UTC)
    claims = {
        "iss": ISSUER,
        "aud": AUDIENCE,
        "sub": subject,
        "roles": roles,
        "name": name,
        "iat": now,
        "exp": now + timedelta(seconds=TOKEN_SECONDS),
    }
    return jwt.encode(claims, PRIVATE_KEY, algorithm="ES256", headers={"kid": KEY_ID})


def first(query: dict[str, list[str]], name: str, default: str = "") -> str:
    return query.get(name, [default])[0].strip()


def page(query: dict[str, list[str]]) -> str:
    form = {
        "app": first(query, "app"),
        "site_key": first(query, "site_key"),
        "mode": first(query, "mode", "anonymous"),
        "sub": first(query, "sub", "user-1"),
        "roles": first(query, "roles", "member"),
        "name": first(query, "name", "Test User"),
    }
    config = {
        "appCode": form["app"],
        "siteKey": form["site_key"] or None,
        "signedIn": form["mode"] == "user",
        "tokenUrl": "/token?" + urlencode({key: form[key] for key in ("sub", "roles", "name")}),
    }
    # JSON inside a script element: escape "<" so the data cannot close the element.
    config_json = json.dumps(config).replace("<", "\\u003c")
    value = {key: html.escape(item, quote=True) for key, item in form.items()}
    checked = {mode: "checked" if form["mode"] == mode else "" for mode in ("anonymous", "user")}
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <title>Dev host page</title>
  <style>
    body {{ font: 15px system-ui, sans-serif; margin: 2rem; max-width: 40rem; }}
    label {{ display: block; margin: .5rem 0; }}
    input[type=text] {{ width: 100%; padding: .3rem; }}
  </style>
</head>
<body>
  <h1>Dev host page</h1>
  <p>Stands in for the site that embeds the chat. Origin: <code id="origin"></code>
     (add it to the app's allowed origins).</p>
  <form method="get">
    <label>App code <input type="text" name="app" value="{value["app"]}" required></label>
    <label>Site key (anonymous visitors) <input type="text" name="site_key" value="{value["site_key"]}"></label>
    <fieldset>
      <legend>Visitor</legend>
      <label><input type="radio" name="mode" value="anonymous" {checked["anonymous"]}> Anonymous</label>
      <label><input type="radio" name="mode" value="user" {checked["user"]}> Signed in (host JWT)</label>
      <label>User id <input type="text" name="sub" value="{value["sub"]}"></label>
      <label>Roles, comma separated <input type="text" name="roles" value="{value["roles"]}"></label>
      <label>Name <input type="text" name="name" value="{value["name"]}"></label>
    </fieldset>
    <button type="submit">Embed the chat</button>
  </form>
  <script>document.getElementById("origin").textContent = location.origin;</script>
  <script id="config" type="application/json">{config_json}</script>
  <script src="{html.escape(HARNESS_URL, quote=True)}/embed.js"></script>
  <script>
    const config = JSON.parse(document.getElementById("config").textContent);
    if (config.appCode) {{
      HarnessChat.init({{
        appCode: config.appCode,
        siteKey: config.siteKey,
        getHostToken: config.signedIn
          ? () => fetch(config.tokenUrl).then((response) => response.text())
          : undefined,
        theme: {{ "--color-primary": "oklch(0.55 0.15 160)" }},
      }});
    }}
  </script>
</body>
</html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        url = urlsplit(self.path)
        query = parse_qs(url.query)
        if url.path == "/.well-known/jwks.json":
            self._send(200, "application/json", json.dumps(jwks()))
        elif url.path == "/token":
            roles = [role.strip() for role in first(query, "roles").split(",") if role.strip()]
            token = sign(first(query, "sub", "user-1"), roles, first(query, "name"))
            self._send(200, "text/plain", token)
        elif url.path == "/":
            self._send(200, "text/html; charset=utf-8", page(query))
        else:
            self._send(404, "text/plain", "not found")

    def _send(self, status: int, content_type: str, body: str) -> None:
        data = body.encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)


if __name__ == "__main__":
    print(f"Dev host page on http://localhost:{PORT} (harness at {HARNESS_URL}, kid {KEY_ID})", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
