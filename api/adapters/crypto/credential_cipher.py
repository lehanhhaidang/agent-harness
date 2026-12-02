"""AES-256-GCM encryption for provider credentials.

Format: `v1:<base64url(nonce || ciphertext+tag)>`. The version prefix lets a
future key provider (for example a KMS) coexist with this one. The context
(workspace and provider) is authenticated as associated data, so a ciphertext
copied to another row fails to decrypt.
"""

import base64
import secrets

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = "v1"
NONCE_LENGTH = 12


class AesGcmCredentialCipher:
    def __init__(self, key: bytes) -> None:
        self._aead = AESGCM(key)

    def encrypt(self, plaintext: str, context: str) -> str:
        nonce = secrets.token_bytes(NONCE_LENGTH)
        sealed = self._aead.encrypt(nonce, plaintext.encode(), context.encode())
        return f"{VERSION}:{base64.urlsafe_b64encode(nonce + sealed).decode()}"

    def decrypt(self, ciphertext: str, context: str) -> str:
        version, _, payload = ciphertext.partition(":")
        if version != VERSION or not payload:
            raise ValueError("unsupported credential ciphertext format")
        raw = base64.urlsafe_b64decode(payload.encode())
        try:
            return self._aead.decrypt(raw[:NONCE_LENGTH], raw[NONCE_LENGTH:], context.encode()).decode()
        except InvalidTag as error:
            raise ValueError("credential ciphertext failed authentication") from error
