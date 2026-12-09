"""Validation at shared signed-message boundaries."""

from base64 import urlsafe_b64encode

import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from throng_api.jsonutil import rsa_jwk_key, strict_json, unb64


def test_nested_json_cannot_redefine_a_signed_member():
    """Reject duplicate keys even inside a nested object."""
    with pytest.raises(ValueError, match="Duplicate JSON member"):
        strict_json(b'{"payload":{"id":1,"id":2}}')


@pytest.mark.parametrize("value", [b"YWJj", "A" * (512 * 1024 + 1)])
def test_base64url_rejects_nontext_and_oversize_values(value):
    """Bound decoding before attempting to process the input."""
    with pytest.raises(ValueError, match="Invalid base64url value"):
        unb64(value)


@pytest.mark.parametrize("value", [{"kty": "RSA"}, {"kty": "EC", "n": "AQ", "e": "AQAB"}])
def test_rsa_jwk_requires_exact_rsa_fields(value):
    """Reject missing RSA parameters and the wrong key type."""
    with pytest.raises(ValueError, match="Invalid RSA JWK"):
        rsa_jwk_key(value)


def test_rsa_jwk_rejects_an_undersized_valid_key():
    """Apply the JOSE size policy even when the key can be constructed."""
    public = rsa.generate_private_key(public_exponent=65537, key_size=1024).public_key()
    numbers = public.public_numbers()
    jwk = {
        "kty": "RSA",
        "n": urlsafe_b64encode(numbers.n.to_bytes(128)).decode().rstrip("="),
        "e": urlsafe_b64encode(numbers.e.to_bytes(3)).decode(),
    }
    with pytest.raises(ValueError, match="Unsupported RSA account key size"):
        rsa_jwk_key(jwk)
