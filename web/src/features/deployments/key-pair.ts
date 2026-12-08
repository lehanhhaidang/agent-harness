/**
 * ES256 (ECDSA P-256) key pairs generated in the browser (spec P2-08 example 9).
 *
 * MDN: `EcKeyGenParams` lists P-256; EC private keys export as PKCS #8 and public keys as JWK
 * (SubtleCrypto.importKey, "Supported formats"); Web Crypto works only in secure contexts, which include
 * http://localhost (Secure contexts). The private key never leaves this browser.
 */

export type PublicJwk = { kty: "EC"; crv: "P-256"; x: string; y: string };

export type GeneratedKeyPair = {
  publicJwk: PublicJwk;
  /** PKCS #8, PEM-wrapped, for the host's environment. Shown once. */
  privatePem: string;
};

const PEM_LINE = 64;

export function canGenerateKeys(): boolean {
  return globalThis.isSecureContext !== false && Boolean(globalThis.crypto?.subtle);
}

export function toPem(der: ArrayBuffer, label = "PRIVATE KEY"): string {
  let binary = "";
  for (const byte of new Uint8Array(der)) binary += String.fromCharCode(byte);
  const base64 = btoa(binary);
  const lines = base64.match(new RegExp(`.{1,${PEM_LINE}}`, "g")) ?? [];
  return [`-----BEGIN ${label}-----`, ...lines, `-----END ${label}-----`, ""].join("\n");
}

export async function generateSigningKeyPair(
  subtle: SubtleCrypto = globalThis.crypto.subtle,
): Promise<GeneratedKeyPair> {
  const pair = await subtle.generateKey({ name: "ECDSA", namedCurve: "P-256" }, true, [
    "sign",
    "verify",
  ]);
  const jwk = await subtle.exportKey("jwk", pair.publicKey);
  const pkcs8 = await subtle.exportKey("pkcs8", pair.privateKey);
  if (jwk.kty !== "EC" || jwk.crv !== "P-256" || !jwk.x || !jwk.y)
    throw new Error("Unexpected public key");
  return { publicJwk: { kty: "EC", crv: "P-256", x: jwk.x, y: jwk.y }, privatePem: toPem(pkcs8) };
}
