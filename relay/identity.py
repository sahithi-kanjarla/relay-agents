"""Make keys, and sign and check data. This is how anyone proves who they are.

Every owner and every agent has two matching keys:
  - a private key: kept secret, used to sign
  - a public key: seen by everyone, used to check a signature
"""

import json

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import (
    Ed25519PrivateKey,
    Ed25519PublicKey,
)


def new_private_key() -> Ed25519PrivateKey:
    return Ed25519PrivateKey.generate()


def public_key_of(private_key: Ed25519PrivateKey) -> str:
    """The public half of a key, written as text."""
    return private_key.public_key().public_bytes_raw().hex()


def sign(private_key: Ed25519PrivateKey, data: dict) -> str:
    return private_key.sign(_to_bytes(data)).hex()


def is_signed_by(public_key: str, data: dict, signature: str) -> bool:
    """True only if the holder of this key signed exactly this data."""
    try:
        key = Ed25519PublicKey.from_public_bytes(bytes.fromhex(public_key))
        key.verify(bytes.fromhex(signature), _to_bytes(data))
        return True
    except (InvalidSignature, ValueError):
        return False


def _to_bytes(data: dict) -> bytes:
    """Write the data the same way every time, so equal data gives equal bytes."""
    return json.dumps(data, sort_keys=True).encode()
