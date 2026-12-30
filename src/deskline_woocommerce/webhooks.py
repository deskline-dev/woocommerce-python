"""Webhook signature verification, matching the Deskline signing scheme."""

from __future__ import annotations

import hashlib
import hmac
import re
import time
from typing import Optional, Union

_SIGNATURE_RE = re.compile(r"^[0-9a-f]{64}$")


def verify_webhook_signature(
    secret: str,
    raw_body: Union[str, bytes],
    header: Optional[str],
    tolerance_seconds: int = 300,
    now_seconds: Optional[int] = None,
) -> bool:
    """Verify a ``Deskline-Signature`` header (``t=<unix>,v1=<hex>``).

    The signature is HMAC-SHA256 over the timestamp, a dot, and the
    raw body, keyed with the endpoint signing secret. Timestamps
    outside the tolerance window (five minutes by default) are
    rejected. Pass the body exactly as received, before any JSON
    parsing and re-serializing.
    """
    if not secret or not header:
        return False
    parts = {}
    for piece in header.split(","):
        key, sep, value = piece.partition("=")
        if sep and key.strip():
            parts[key.strip()] = value.strip()
    try:
        timestamp = int(parts.get("t", ""))
    except ValueError:
        return False
    signature = parts.get("v1", "")
    if not _SIGNATURE_RE.match(signature):
        return False
    now = int(time.time()) if now_seconds is None else now_seconds
    if abs(now - timestamp) > tolerance_seconds:
        return False
    body_bytes = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
    expected = hmac.new(
        secret.encode("utf-8"),
        ("%d." % timestamp).encode("utf-8") + body_bytes,
        hashlib.sha256,
    ).hexdigest()
    return hmac.compare_digest(expected, signature)
