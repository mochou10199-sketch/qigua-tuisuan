"""Hashing helpers used for privacy-preserving request fingerprints.

Hashing is one-way and is therefore not a replacement for encryption.  The
application uses HMAC-SHA-256 for identifiers and integrity digests, while
``storage.py`` continues to use AES-256-GCM when the original payload must be
recovered by the local history UI.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def sha256_hex(value: bytes | str) -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    return hashlib.sha256(raw).hexdigest()


def hmac_sha256_hex(value: bytes | str, key: bytes, purpose: str = "qigua") -> str:
    raw = value.encode("utf-8") if isinstance(value, str) else value
    scoped = purpose.encode("utf-8") + b"\0" + raw
    return hmac.new(key, scoped, hashlib.sha256).hexdigest()


def payload_hmac(value: Any, key: bytes, purpose: str = "payload") -> str:
    return hmac_sha256_hex(canonical_json(value), key, purpose)

