"""Errors carrying the Deskline error envelope.

Every Deskline API error has the same shape: a stable ``code``, a
human ``message``, ``fix`` text that says what to change, a
``guide_url``, and ``details`` carrying the ``request_id``. This
module mirrors that envelope so failures can be logged or shown to a
user without extra parsing.
"""

from __future__ import annotations

from typing import Any, Dict, Optional


class DesklineError(Exception):
    """An API error with status, code, fix text, and request ID."""

    def __init__(
        self,
        status: int,
        body: Optional[Dict[str, Any]] = None,
        fallback_request_id: Optional[str] = None,
    ) -> None:
        err: Dict[str, Any] = {}
        if isinstance(body, dict) and isinstance(body.get("error"), dict):
            err = body["error"]
        message = err.get("message")
        if not isinstance(message, str) or not message:
            message = "Deskline request failed with status %d." % status
        super().__init__(message)
        self.status = status
        self.message = message
        code = err.get("code")
        self.code = code if isinstance(code, str) and code else "UNKNOWN_ERROR"
        fix = err.get("fix")
        self.fix = fix if isinstance(fix, str) else ""
        guide = err.get("guideUrl")
        self.guide_url = guide if isinstance(guide, str) else ""
        details = err.get("details")
        self.details: Dict[str, Any] = details if isinstance(details, dict) else {}
        request_id = self.details.get("requestId")
        self.request_id: Optional[str] = (
            request_id if isinstance(request_id, str) else fallback_request_id
        )

    def __repr__(self) -> str:
        return "DesklineError(status=%r, code=%r, request_id=%r)" % (
            self.status, self.code, self.request_id)


class APIConnectionError(Exception):
    """The request never produced an HTTP response (DNS, TLS, timeout).

    The original exception is available as ``__cause__``. Retries
    apply only to safe requests: reads, or writes carrying an
    idempotency key.
    """

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message
        self.code = "TRANSPORT_ERROR"
        self.request_id: Optional[str] = None


class APIConnectionTimeoutError(APIConnectionError):
    """A request that exceeded the configured timeout."""
