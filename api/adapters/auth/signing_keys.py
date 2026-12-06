"""Validate ES256 (EC P-256) public JWKs and compute RFC 7638 SHA-256 thumbprints."""

import base64
import hashlib
import json
import re
import secrets
import string
from collections.abc import Callable, Mapping
from typing import Any

from cryptography.hazmat.primitives.asymmetric.ec import SECP256R1, EllipticCurvePublicKey
from jwt.algorithms import ECAlgorithm
from jwt.exceptions import PyJWTError

from services.deployments.contracts import InvalidSigningKeyError, ValidatedSigningKey

FORBIDDEN_JWK_FIELDS = frozenset({"d", "p", "q", "dp", "dq", "qi", "oth", "k"})
KID_PATTERN = re.compile(r"^[A-Za-z0-9._-]{1,64}$")
B64URL_PATTERN = re.compile(r"^[A-Za-z0-9_-]+={0,2}$")
P256_COORD_BYTES = 32
KID_RANDOM_CHARS = 12
_KID_ALPHABET = string.ascii_lowercase + string.digits


def _default_kid() -> str:
    suffix = "".join(secrets.choice(_KID_ALPHABET) for _ in range(KID_RANDOM_CHARS))
    return f"key_{suffix}"


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _decode_coord(value: Any) -> bytes:
    if not isinstance(value, str) or not value or not B64URL_PATTERN.match(value):
        raise InvalidSigningKeyError
    padded = value + "=" * (-len(value) % 4)
    try:
        decoded = base64.urlsafe_b64decode(padded.encode("ascii"))
    except ValueError as error:
        raise InvalidSigningKeyError from error
    if len(decoded) != P256_COORD_BYTES:
        raise InvalidSigningKeyError
    return decoded


def _check_metadata_fields(public_jwk: Mapping[str, Any]) -> None:
    if any(field in public_jwk for field in FORBIDDEN_JWK_FIELDS):
        raise InvalidSigningKeyError("Private key material is not allowed. Submit only the public JWK.")
    if public_jwk.get("kty") != "EC" or public_jwk.get("crv") != "P-256":
        raise InvalidSigningKeyError
    use = public_jwk.get("use")
    if use is not None and use != "sig":
        raise InvalidSigningKeyError
    alg = public_jwk.get("alg")
    if alg is not None and alg != "ES256":
        raise InvalidSigningKeyError
    key_ops = public_jwk.get("key_ops")
    if key_ops is not None and (not isinstance(key_ops, list) or not key_ops or set(key_ops) != {"verify"}):
        raise InvalidSigningKeyError


def _resolve_kid(raw_kid: Any, make_kid: Callable[[], str]) -> str:
    if raw_kid is None or raw_kid == "":
        return make_kid()
    if not isinstance(raw_kid, str) or not KID_PATTERN.match(raw_kid):
        raise InvalidSigningKeyError("The key ID (`kid`) may contain only letters, digits, '.', '_', and '-'.")
    return raw_kid


def _canonical_coords(x_raw: Any, y_raw: Any) -> tuple[str, str]:
    x_norm = _b64url_encode(_decode_coord(x_raw))
    y_norm = _b64url_encode(_decode_coord(y_raw))
    minimal = json.dumps({"kty": "EC", "crv": "P-256", "x": x_norm, "y": y_norm})
    try:
        loaded = ECAlgorithm.from_jwk(minimal)
    except (PyJWTError, ValueError, TypeError) as error:
        raise InvalidSigningKeyError from error
    if not isinstance(loaded, EllipticCurvePublicKey) or not isinstance(loaded.curve, SECP256R1):
        raise InvalidSigningKeyError
    numbers = loaded.public_numbers()
    return (
        _b64url_encode(numbers.x.to_bytes(P256_COORD_BYTES, "big")),
        _b64url_encode(numbers.y.to_bytes(P256_COORD_BYTES, "big")),
    )


def compute_ec_jwk_thumbprint(x: str, y: str) -> str:
    """RFC 7638 §3.1 SHA-256 thumbprint over lexicographically sorted required EC members."""
    canonical = json.dumps({"crv": "P-256", "kty": "EC", "x": x, "y": y}, separators=(",", ":"), sort_keys=True)
    return _b64url_encode(hashlib.sha256(canonical.encode("ascii")).digest())


class PyJwkSigningKeyValidator:
    def __init__(self, make_kid: Callable[[], str] = _default_kid) -> None:
        self._make_kid = make_kid

    def validate(self, public_jwk: Mapping[str, Any]) -> ValidatedSigningKey:
        _check_metadata_fields(public_jwk)
        x, y = _canonical_coords(public_jwk.get("x"), public_jwk.get("y"))
        kid = _resolve_kid(public_jwk.get("kid"), self._make_kid)
        thumbprint = compute_ec_jwk_thumbprint(x, y)
        return ValidatedSigningKey(
            kid=kid,
            jwk_thumbprint=thumbprint,
            public_jwk={
                "kty": "EC",
                "crv": "P-256",
                "x": x,
                "y": y,
                "use": "sig",
                "alg": "ES256",
                "kid": kid,
            },
        )
