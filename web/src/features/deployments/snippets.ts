/**
 * Code a host copies to connect a deployment (spec P2-08 example 11). Values come from the deployment;
 * secrets never appear: the private key and API key are read from environment variables.
 */

export const SIGNING_KEY_ENV = "HARNESS_SIGNING_KEY";
export const API_KEY_ENV = "HARNESS_API_KEY";

export type WidgetSnippetInput = {
  origin: string;
  code: string;
  siteKey: string | null;
  anonymous: boolean;
  hostSignIn: boolean;
};

export type TokenSnippetInput = {
  kid: string;
  issuer: string | null;
  audience: string | null;
};

export function widgetHtml({
  origin,
  code,
  siteKey,
  anonymous,
  hostSignIn,
}: WidgetSnippetInput): string {
  const lines = [`    appCode: "${code}",`];
  if (anonymous && siteKey) lines.push(`    siteKey: "${siteKey}",`);
  if (hostSignIn) lines.push(`    getHostToken: () => fetch("/chat-token").then((r) => r.text()),`);
  return [
    `<script src="${origin}/embed.js"></script>`,
    "<script>",
    "  const chat = HarnessChat.init({",
    ...lines,
    "  });",
    "  // On sign-out: chat.destroy();",
    "</script>",
    "",
  ].join("\n");
}

function claims({ issuer, audience }: TokenSnippetInput, indent: string): string[] {
  const rows = [`${indent}sub: user.id,`];
  if (issuer) rows.push(`${indent}iss: "${issuer}",`);
  if (audience) rows.push(`${indent}aud: "${audience}",`);
  return rows;
}

export function tokenNode(input: TokenSnippetInput): string {
  return [
    'import { SignJWT, importPKCS8 } from "jose";',
    "",
    `const key = await importPKCS8(process.env.${SIGNING_KEY_ENV}, "ES256");`,
    "",
    "// GET /chat-token for the signed-in user:",
    "export async function chatToken(user) {",
    "  return new SignJWT({",
    ...claims(input, "    "),
    "    name: user.name,",
    "    email: user.email,",
    "  })",
    `    .setProtectedHeader({ alg: "ES256", kid: "${input.kid}" })`,
    "    .setIssuedAt()",
    '    .setExpirationTime("5m")',
    "    .sign(key);",
    "}",
    "",
  ].join("\n");
}

export function tokenPython(input: TokenSnippetInput): string {
  const payload = [
    '        "sub": user.id,',
    ...(input.issuer ? [`        "iss": "${input.issuer}",`] : []),
    ...(input.audience ? [`        "aud": "${input.audience}",`] : []),
    '        "name": user.name,',
    '        "email": user.email,',
    '        "iat": now,',
    '        "exp": now + timedelta(minutes=5),',
  ];
  return [
    "import os",
    "from datetime import UTC, datetime, timedelta",
    "",
    "import jwt  # PyJWT with cryptography",
    "",
    `PRIVATE_KEY = os.environ["${SIGNING_KEY_ENV}"]`,
    "",
    "",
    "def chat_token(user) -> str:",
    "    now = datetime.now(UTC)",
    "    payload = {",
    ...payload,
    "    }",
    `    return jwt.encode(payload, PRIVATE_KEY, algorithm="ES256", headers={"kid": "${input.kid}"})`,
    "",
  ].join("\n");
}

export function apiCurl(origin: string, streaming: boolean): string {
  const mode = streaming ? ', "response_mode": "streaming"' : "";
  return [
    `curl ${origin}/v1/chat/messages \\`,
    `  -H "Authorization: Bearer $${API_KEY_ENV}" \\`,
    '  -H "Content-Type: application/json" \\',
    `  -d '{"query": "Hello", "external_user_id": "user-42", "conversation_id": "latest"${mode}}'`,
    "",
  ].join("\n");
}

export function apiNode(origin: string): string {
  return [
    `const res = await fetch("${origin}/v1/chat/messages", {`,
    '  method: "POST",',
    "  headers: {",
    `    Authorization: \`Bearer \${process.env.${API_KEY_ENV}}\`,`,
    '    "Content-Type": "application/json",',
    "  },",
    '  body: JSON.stringify({ query: "Hello", external_user_id: "user-42", conversation_id: "latest" }),',
    "});",
    "const { answer, sources } = await res.json();",
    "",
  ].join("\n");
}

export function apiPython(origin: string): string {
  return [
    "import os",
    "",
    "import httpx",
    "",
    "res = httpx.post(",
    `    "${origin}/v1/chat/messages",`,
    `    headers={"Authorization": f"Bearer {os.environ['${API_KEY_ENV}']}"},`,
    '    json={"query": "Hello", "external_user_id": "user-42", "conversation_id": "latest"},',
    "    timeout=150,",
    ")",
    'answer = res.json()["answer"]',
    "",
  ].join("\n");
}

export function workflowCurl(origin: string, name: string): string {
  return [
    `curl ${origin}/v1/workflows/${name}/runs \\`,
    `  -H "Authorization: Bearer $${API_KEY_ENV}" \\`,
    '  -H "Content-Type: application/json" \\',
    `  -d '{"inputs": {}, "external_user_id": "user-42"}'`,
    "",
  ].join("\n");
}

/** The shape most MCP clients read; the key stays in an environment variable. */
export function mcpConfig(origin: string): string {
  const headers = { Authorization: `Bearer \${${API_KEY_ENV}}` };
  const workflows = { type: "http", url: `${origin}/v1/mcp`, headers };
  return `${JSON.stringify({ mcpServers: { workflows } }, null, 2)}\n`;
}
