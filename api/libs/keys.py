"""Derive independent keys from the master key.

Each purpose (session signing, CSRF, credential encryption) gets its own key, so
compromising one use does not expose the others.
"""

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

KEY_LENGTH = 32
SALT = b"agent-harness/v1"
"""Carries the project's first name on purpose. It is part of every derived key: changing it makes every saved
credential unreadable and signs everyone out."""


def derive_key(master_key: str, purpose: str) -> bytes:
    """32-byte key for `purpose`, derived with HKDF-SHA256. Same inputs always give the same key."""
    hkdf = HKDF(algorithm=hashes.SHA256(), length=KEY_LENGTH, salt=SALT, info=purpose.encode())
    return hkdf.derive(master_key.encode())
