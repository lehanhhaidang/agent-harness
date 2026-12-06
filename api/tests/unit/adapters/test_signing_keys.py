"""Unit tests for ES256 (EC P-256) public JWK validation and RFC 7638 thumbprints."""

import json

import pytest
from cryptography.hazmat.primitives.asymmetric import ec
from jwt.algorithms import ECAlgorithm

from adapters.auth.signing_keys import PyJwkSigningKeyValidator
from services.deployments.contracts import InvalidSigningKeyError


def _web_crypto_public_jwk() -> tuple[ec.EllipticCurvePrivateKey, dict[str, object]]:
    private_key = ec.generate_private_key(ec.SECP256R1())
    raw = json.loads(ECAlgorithm.to_jwk(private_key.public_key()))
    return private_key, {**raw, "ext": True, "key_ops": ["verify"]}


def test_validates_web_crypto_jwk_and_computes_deterministic_rfc7638_thumbprint() -> None:
    _, jwk = _web_crypto_public_jwk()
    validator = PyJwkSigningKeyValidator()

    first = validator.validate(jwk)
    second = validator.validate({**jwk, "kid": "kms-2026.01"})

    assert first.kid.startswith("key_")
    assert len(first.kid) == 16
    assert second.kid == "kms-2026.01"
    assert first.jwk_thumbprint == second.jwk_thumbprint
    assert len(first.jwk_thumbprint) == 43
    assert set(first.public_jwk) == {"kty", "crv", "x", "y", "use", "alg", "kid"}
    assert (first.public_jwk["use"], first.public_jwk["alg"]) == ("sig", "ES256")


@pytest.mark.parametrize(
    "bad_override",
    [
        {"d": "secret-private-scalar"},
        {"k": "symmetric-secret"},
        {"p": "rsa-prime"},
        {"kty": "RSA"},
        {"crv": "P-384"},
        {"alg": "ES384"},
        {"use": "enc"},
        {"key_ops": ["sign"]},
        {"key_ops": ["verify", "sign"]},
        {"kid": "bad kid with spaces"},
        {"x": "not-32-bytes"},
        {"x": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA", "y": "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA"},
    ],
)
def test_rejects_private_material_wrong_curve_and_off_curve_points(bad_override: dict[str, object]) -> None:
    _, base = _web_crypto_public_jwk()
    validator = PyJwkSigningKeyValidator()

    with pytest.raises(InvalidSigningKeyError):
        validator.validate({**base, **bad_override})


def test_rejects_exported_full_private_jwk() -> None:
    private_key = ec.generate_private_key(ec.SECP256R1())
    full_jwk = json.loads(ECAlgorithm.to_jwk(private_key))

    with pytest.raises(InvalidSigningKeyError, match="Private key material"):
        PyJwkSigningKeyValidator().validate(full_jwk)
