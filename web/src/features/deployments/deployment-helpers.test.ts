import { describe, expect, it } from "vitest";

import { buildAiPrompt } from "./ai-prompt";
import { generateSigningKeyPair, toPem } from "./key-pair";
import { apiCurl, tokenNode, tokenPython, widgetHtml } from "./snippets";

describe("generateSigningKeyPair", () => {
  it("makes a P-256 pair whose private PEM signs what the public JWK verifies", async () => {
    const { publicJwk, privatePem } = await generateSigningKeyPair();
    expect(publicJwk).toMatchObject({ kty: "EC", crv: "P-256" });
    expect(Object.keys(publicJwk).sort()).toEqual(["crv", "kty", "x", "y"]);
    expect(privatePem.startsWith("-----BEGIN PRIVATE KEY-----\n")).toBe(true);

    const body = privatePem.replace(/-----[^-]+-----|\s/g, "");
    const der = Uint8Array.from(atob(body), (char) => char.charCodeAt(0));
    const subtle = globalThis.crypto.subtle;
    const signer = await subtle.importKey(
      "pkcs8",
      der,
      { name: "ECDSA", namedCurve: "P-256" },
      false,
      ["sign"],
    );
    const verifier = await subtle.importKey(
      "jwk",
      publicJwk,
      { name: "ECDSA", namedCurve: "P-256" },
      false,
      ["verify"],
    );
    const data = new TextEncoder().encode("hello");
    const signature = await subtle.sign({ name: "ECDSA", hash: "SHA-256" }, signer, data);
    expect(await subtle.verify({ name: "ECDSA", hash: "SHA-256" }, verifier, signature, data)).toBe(
      true,
    );
  });

  it("wraps DER in 64-character PEM lines", () => {
    const pem = toPem(new Uint8Array(100).buffer);
    expect(
      pem
        .split("\n")
        .slice(1, -2)
        .every((line) => line.length <= 64),
    ).toBe(true);
  });
});

describe("snippets", () => {
  it("fills the widget loader and leaves out what the deployment does not use", () => {
    const anonymous = widgetHtml({
      origin: "https://chat.example",
      code: "abc",
      siteKey: "pk_1",
      anonymous: true,
      hostSignIn: false,
    });
    const signedIn = widgetHtml({
      origin: "https://chat.example",
      code: "abc",
      siteKey: "pk_1",
      anonymous: false,
      hostSignIn: true,
    });

    expect(anonymous).toContain('siteKey: "pk_1"');
    expect(anonymous).not.toContain("getHostToken");
    expect(signedIn).toContain("getHostToken");
    expect(signedIn).not.toContain("pk_1");
  });

  it("signs tokens with the kid and reads the private key from the environment", () => {
    const input = {
      kid: "key_abc",
      rolesClaim: "realm_access.roles",
      issuer: "https://idp",
      audience: null,
    };
    for (const code of [tokenNode(input), tokenPython(input)]) {
      expect(code).toContain("key_abc");
      expect(code).toContain("HARNESS_SIGNING_KEY");
      expect(code).toContain("realm_access.roles");
      expect(code).toContain("https://idp");
    }
    expect(apiCurl("https://chat.example", true)).toContain('"response_mode": "streaming"');
  });
});

describe("buildAiPrompt", () => {
  const input = {
    kind: "widget" as const,
    origin: "https://chat.example",
    code: "abc",
    kids: ["key_abc"],
    rolesClaim: "roles",
    roleMode: "explicit" as const,
    roles: ["guest", "staff"],
    issuer: null,
    audience: "harness",
  };

  it("contains the values the host needs and no secret", () => {
    const prompt = buildAiPrompt("en", input);
    expect(prompt).toContain("abc");
    expect(prompt).toContain("key_abc");
    expect(prompt).toContain("guest, staff");
    expect(prompt).toContain('aud = "harness"');
    expect(prompt).toContain("chat.destroy()");
    expect(prompt).not.toMatch(/pk_|harness_sk_|BEGIN PRIVATE KEY/);
  });

  it("follows the UI language", () => {
    expect(buildAiPrompt("vi", input)).toContain("Kết nối ứng dụng");
  });
});
