"""Strict JSON and JOSE primitives shared by signed protocol adapters."""

import base64
import json

from cryptography.hazmat.primitives.asymmetric import rsa


def strict_json(data):
    """Reject duplicate members and non-standard numeric constants."""

    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise ValueError("Duplicate JSON member")
            result[key] = value
        return result

    return json.loads(
        data,
        object_pairs_hook=unique,
        parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)),
    )


def unb64(value):
    """Decode unpadded base64url with a bounded input."""
    if not isinstance(value, str) or len(value) > 512 * 1024:
        raise ValueError("Invalid base64url value")
    return base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)


def rsa_jwk_key(jwk):
    """Build an RSA public key from a minimal JWK."""
    if set(jwk) != {"kty", "n", "e"} or jwk["kty"] != "RSA":
        raise ValueError("Invalid RSA JWK")
    key = rsa.RSAPublicNumbers(
        int.from_bytes(unb64(jwk["e"]), "big"), int.from_bytes(unb64(jwk["n"]), "big")
    ).public_key()
    if not 2048 <= key.key_size <= 4096:
        raise ValueError("Unsupported RSA account key size")
    return key
