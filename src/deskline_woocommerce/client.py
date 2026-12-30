"""Sync Deskline WooCommerce client.

Zero runtime dependencies: the client uses ``urllib.request`` from
the standard library.

A transport is any callable with this shape::

    transport(method, url, headers, body_bytes, timeout_seconds)
        -> (status, response_headers, response_body_bytes)

Response header names may use any case. A transport raises an
exception for network-level failures; HTTP error statuses are
returned, not raised.
"""

from __future__ import annotations

import json
import os
import random
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from email.utils import parsedate_to_datetime
from typing import Any, Callable, Dict, List, Mapping, Optional, Tuple

from .errors import APIConnectionError, APIConnectionTimeoutError, DesklineError

__version__ = "0.1.0"

SERVICE_ID = "woocommerce"
CATEGORY = "ecommerce"

RESOURCES = [
    {
        "resource": "customers",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    },
    {
        "resource": "listing",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    },
    {
        "resource": "orders",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    },
    {
        "resource": "products",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    },
    {
        "resource": "settings",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    },
    {
        "resource": "stores",
        "operations": [
            "list",
            "get",
            "create",
            "update",
            "void",
            "delete",
            "batch"
        ]
    }
]

_RETRYABLE_STATUSES = (429, 502, 503, 504)
_DEFAULT_BASE_URL = "https://deskline.dev"

Transport = Callable[
    [str, str, Dict[str, str], Optional[bytes], float],
    Tuple[int, Mapping[str, str], bytes],
]


def _urllib_transport(method, url, headers, body, timeout):
    request = urllib.request.Request(url, data=body, method=method)
    for key, value in headers.items():
        request.add_header(key, value)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, dict(response.headers.items()), response.read()
    except urllib.error.HTTPError as err:
        return err.code, dict(err.headers.items()) if err.headers else {}, err.read()


def _header(headers: Mapping[str, str], name: str) -> Optional[str]:
    for key, value in headers.items():
        if key.lower() == name.lower():
            return value
    return None


def _parse(status, headers, raw):
    parsed: Any = {}
    if raw:
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (ValueError, UnicodeDecodeError):
            parsed = {}
    if 200 <= status < 300:
        return parsed
    raise DesklineError(status, parsed, _header(headers, "x-request-id"))


class _Base:
    def __init__(self, api_key=None, base_url=None, timeout_seconds=60.0,
                 max_retries=2, retry_base_seconds=0.25, transport=None,
                 sleep=time.sleep):
        self.api_key = api_key if api_key is not None else os.environ.get("DESKLINE_API_KEY")
        if not self.api_key:
            raise ValueError(
                "A Deskline API key is required: pass api_key or set DESKLINE_API_KEY.")
        self.base_url = (base_url or os.environ.get("DESKLINE_BASE_URL")
                         or _DEFAULT_BASE_URL).rstrip("/")
        self.timeout_seconds = float(timeout_seconds)
        self.max_retries = int(max_retries)
        self.retry_base_seconds = float(retry_base_seconds)
        self.transport = transport or _urllib_transport
        self.sleep = sleep

    def _headers(self, extra=None):
        headers = {
            "authorization": "Bearer " + self.api_key,
            "content-type": "application/json",
            "accept": "application/json",
            "user-agent": "deskline-woocommerce-python/" + __version__,
        }
        if extra:
            headers.update(extra)
        return headers

    def _backoff(self, attempt, headers):
        retry_after = _header(headers, "retry-after") if headers else None
        if retry_after:
            try:
                return min(max(float(retry_after), 0.0), 30.0)
            except ValueError:
                try:
                    when = parsedate_to_datetime(retry_after)
                    return min(max(when.timestamp() - time.time(), 0.0), 30.0)
                except (TypeError, ValueError):
                    pass
        return self.retry_base_seconds * (2 ** attempt) + random.random() * self.retry_base_seconds

    def _dispatch_body(self, resource, operation, consumer_id=None,
                       company_id=None, record=None, record_id=None,
                       limit=None, cursor=None, scopes=None, extra=None):
        body: Dict[str, Any] = {
            "serviceId": SERVICE_ID,
            "category": CATEGORY,
            "resource": resource,
            "operation": operation,
            "scopes": scopes or [
                resource + ":read", resource + ":write", resource + ":delete"],
        }
        if consumer_id:
            body["consumerId"] = consumer_id
        if company_id:
            body["companyId"] = company_id
        if record is not None:
            body["record"] = record
        if record_id is not None:
            body["id"] = record_id
        if limit is not None:
            body["limit"] = limit
        if cursor is not None:
            body["cursor"] = cursor
        if extra:
            body.update(extra)
        return body

    def _dispatch_headers(self, consumer_id=None):
        headers = {"x-deskline-service-id": SERVICE_ID}
        if consumer_id:
            headers["x-deskline-consumer-id"] = consumer_id
        return headers


class DesklineWoocommerceClient(_Base):
    """Deskline client for WooCommerce. Server-side only: the API key
    is a secret, so never ship it in a browser or a mobile app."""

    def _client_call(self, _kind, body, consumer_id=None):
        return self.dispatch_raw(body, consumer_id=consumer_id)

    def request(self, method, path, body=None, extra_headers=None,
                idempotency_key=None):
        """Generic request helper for any documented operation."""
        headers = self._headers(extra_headers)
        safe = method.upper() == "GET"
        if method.upper() != "GET":
            if isinstance(idempotency_key, str) and idempotency_key:
                headers["idempotency-key"] = idempotency_key
                safe = True
            elif idempotency_key is not False:
                headers["idempotency-key"] = str(uuid.uuid4())
                safe = True
        payload = None if body is None else json.dumps(body).encode("utf-8")
        last_error: Optional[Exception] = None
        for attempt in range(self.max_retries + 1):
            try:
                status, resp_headers, raw = self.transport(
                    method.upper(), self.base_url + path, headers, payload,
                    self.timeout_seconds)
            except Exception as err:  # network-level failure
                last_error = APIConnectionError("Deskline request did not complete.")
                last_error.__cause__ = err
                if not safe or attempt == self.max_retries:
                    raise last_error
                self.sleep(self._backoff(attempt, None))
                continue
            try:
                return _parse(status, resp_headers, raw)
            except DesklineError as err:
                last_error = err
                if not safe or status not in _RETRYABLE_STATUSES or attempt == self.max_retries:
                    raise
                self.sleep(self._backoff(attempt, resp_headers))
        raise last_error if last_error else RuntimeError("Request failed.")

    def health(self):
        """Service health."""
        return self.request("GET", "/health")

    def dispatch(self, resource, operation, consumer_id=None, **fields):
        """One unified dispatch call for WooCommerce."""
        body = self._dispatch_body(resource, operation, consumer_id=consumer_id,
                                   **fields)
        return self.dispatch_raw(body, consumer_id=consumer_id)

    def dispatch_raw(self, body, consumer_id=None):
        return self.request("POST", "/v1/platform/dispatch", body,
                            extra_headers=self._dispatch_headers(consumer_id))

    def for_consumer(self, consumer_id):
        """Bind the client to one end user so calls stay scoped."""
        return BoundWoocommerceConsumer(self, consumer_id)

    # Hosted connect and webhooks, shared by every Deskline connector.

    def list_end_users(self):
        return self.request("GET", "/v1/end-users")

    def create_end_user(self, input_data):
        return self.request("POST", "/v1/end-users", dict(input_data))

    def get_end_user(self, end_user_id):
        return self.request("GET", "/v1/end-users/" + urllib.parse.quote(str(end_user_id), safe=""))

    def create_auth_session(self, input_data):
        return self.request("POST", "/v1/auth-sessions", dict(input_data))

    def list_webhook_endpoints(self):
        return self.request("GET", "/v1/webhook-endpoints")

    def create_webhook_endpoint(self, input_data):
        return self.request("POST", "/v1/webhook-endpoints", dict(input_data))

    def list_customers(self, consumer_id=None, limit=None, cursor=None):
        """List one page of customers records."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_customers(self, consumer_id=None, limit=None):
        """Fetch every customers record, following cursors."""
        return list(self.iterate_customers(consumer_id=consumer_id, limit=limit))

    def iterate_customers(self, consumer_id=None, limit=None):
        """Yield every customers record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_customers(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_customers(self, record_id, consumer_id=None):
        """Get one customers record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_customers(self, record, consumer_id=None):
        """Create a customers record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_customers(self, record_id, record, consumer_id=None):
        """Update a customers record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_customers(self, record_id, consumer_id=None):
        """Void a customers record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_customers(self, record_id, consumer_id=None):
        """Delete a customers record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_customers(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many customers records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "customers", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)

    def list_listing(self, consumer_id=None, limit=None, cursor=None):
        """List one page of listing records."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_listing(self, consumer_id=None, limit=None):
        """Fetch every listing record, following cursors."""
        return list(self.iterate_listing(consumer_id=consumer_id, limit=limit))

    def iterate_listing(self, consumer_id=None, limit=None):
        """Yield every listing record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_listing(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_listing(self, record_id, consumer_id=None):
        """Get one listing record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_listing(self, record, consumer_id=None):
        """Create a listing record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_listing(self, record_id, record, consumer_id=None):
        """Update a listing record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_listing(self, record_id, consumer_id=None):
        """Void a listing record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_listing(self, record_id, consumer_id=None):
        """Delete a listing record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_listing(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many listing records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "listing", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)

    def list_orders(self, consumer_id=None, limit=None, cursor=None):
        """List one page of orders records."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_orders(self, consumer_id=None, limit=None):
        """Fetch every orders record, following cursors."""
        return list(self.iterate_orders(consumer_id=consumer_id, limit=limit))

    def iterate_orders(self, consumer_id=None, limit=None):
        """Yield every orders record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_orders(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_orders(self, record_id, consumer_id=None):
        """Get one orders record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_orders(self, record, consumer_id=None):
        """Create a orders record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_orders(self, record_id, record, consumer_id=None):
        """Update a orders record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_orders(self, record_id, consumer_id=None):
        """Void a orders record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_orders(self, record_id, consumer_id=None):
        """Delete a orders record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_orders(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many orders records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "orders", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)

    def list_products(self, consumer_id=None, limit=None, cursor=None):
        """List one page of products records."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_products(self, consumer_id=None, limit=None):
        """Fetch every products record, following cursors."""
        return list(self.iterate_products(consumer_id=consumer_id, limit=limit))

    def iterate_products(self, consumer_id=None, limit=None):
        """Yield every products record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_products(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_products(self, record_id, consumer_id=None):
        """Get one products record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_products(self, record, consumer_id=None):
        """Create a products record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_products(self, record_id, record, consumer_id=None):
        """Update a products record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_products(self, record_id, consumer_id=None):
        """Void a products record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_products(self, record_id, consumer_id=None):
        """Delete a products record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_products(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many products records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "products", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)

    def list_settings(self, consumer_id=None, limit=None, cursor=None):
        """List one page of settings records."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_settings(self, consumer_id=None, limit=None):
        """Fetch every settings record, following cursors."""
        return list(self.iterate_settings(consumer_id=consumer_id, limit=limit))

    def iterate_settings(self, consumer_id=None, limit=None):
        """Yield every settings record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_settings(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_settings(self, record_id, consumer_id=None):
        """Get one settings record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_settings(self, record, consumer_id=None):
        """Create a settings record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_settings(self, record_id, record, consumer_id=None):
        """Update a settings record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_settings(self, record_id, consumer_id=None):
        """Void a settings record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_settings(self, record_id, consumer_id=None):
        """Delete a settings record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_settings(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many settings records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "settings", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)

    def list_stores(self, consumer_id=None, limit=None, cursor=None):
        """List one page of stores records."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "list", consumer_id=consumer_id, limit=limit, cursor=cursor),
            consumer_id=consumer_id)

    def list_all_stores(self, consumer_id=None, limit=None):
        """Fetch every stores record, following cursors."""
        return list(self.iterate_stores(consumer_id=consumer_id, limit=limit))

    def iterate_stores(self, consumer_id=None, limit=None):
        """Yield every stores record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_stores(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_stores(self, record_id, consumer_id=None):
        """Get one stores record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "get", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def create_stores(self, record, consumer_id=None):
        """Create a stores record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "create", consumer_id=consumer_id, record=record),
            consumer_id=consumer_id)

    def update_stores(self, record_id, record, consumer_id=None):
        """Update a stores record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "update", consumer_id=consumer_id, record=record,
            record_id=record_id), consumer_id=consumer_id)

    def void_stores(self, record_id, consumer_id=None):
        """Void a stores record by ID."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "void", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def delete_stores(self, record_id, consumer_id=None):
        """Delete a stores record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "delete", consumer_id=consumer_id, record_id=record_id),
            consumer_id=consumer_id)

    def batch_stores(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many stores records in a single dispatch."""
        return self._client_call("dispatch", self._dispatch_body(
            "stores", "batch", consumer_id=consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=consumer_id)


class BoundWoocommerceConsumer:
    """A WooCommerce client bound to one end user (consumer)."""

    def __init__(self, client, consumer_id):
        self._client = client
        self._consumer_id = consumer_id

    def _client_call(self, _kind, body, consumer_id=None):
        return self._client.dispatch_raw(body, consumer_id=self._consumer_id)

    def dispatch(self, resource, operation, **fields):
        return self._client.dispatch(resource, operation,
                                     consumer_id=self._consumer_id, **fields)

    def list_customers(self, limit=None, cursor=None):
        """List one page of customers records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_customers(self, limit=None):
        """Fetch every customers record, following cursors."""
        return list(self.iterate_customers(limit=limit))

    def iterate_customers(self, limit=None):
        """Yield every customers record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_customers(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_customers(self, record_id):
        """Get one customers record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_customers(self, record):
        """Create a customers record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_customers(self, record_id, record):
        """Update a customers record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_customers(self, record_id):
        """Void a customers record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_customers(self, record_id):
        """Delete a customers record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_customers(self, records, item_operation="create"):
        """Run one operation over many customers records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "customers", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

    def list_listing(self, limit=None, cursor=None):
        """List one page of listing records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_listing(self, limit=None):
        """Fetch every listing record, following cursors."""
        return list(self.iterate_listing(limit=limit))

    def iterate_listing(self, limit=None):
        """Yield every listing record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_listing(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_listing(self, record_id):
        """Get one listing record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_listing(self, record):
        """Create a listing record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_listing(self, record_id, record):
        """Update a listing record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_listing(self, record_id):
        """Void a listing record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_listing(self, record_id):
        """Delete a listing record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_listing(self, records, item_operation="create"):
        """Run one operation over many listing records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "listing", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

    def list_orders(self, limit=None, cursor=None):
        """List one page of orders records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_orders(self, limit=None):
        """Fetch every orders record, following cursors."""
        return list(self.iterate_orders(limit=limit))

    def iterate_orders(self, limit=None):
        """Yield every orders record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_orders(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_orders(self, record_id):
        """Get one orders record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_orders(self, record):
        """Create a orders record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_orders(self, record_id, record):
        """Update a orders record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_orders(self, record_id):
        """Void a orders record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_orders(self, record_id):
        """Delete a orders record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_orders(self, records, item_operation="create"):
        """Run one operation over many orders records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "orders", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

    def list_products(self, limit=None, cursor=None):
        """List one page of products records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_products(self, limit=None):
        """Fetch every products record, following cursors."""
        return list(self.iterate_products(limit=limit))

    def iterate_products(self, limit=None):
        """Yield every products record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_products(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_products(self, record_id):
        """Get one products record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_products(self, record):
        """Create a products record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_products(self, record_id, record):
        """Update a products record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_products(self, record_id):
        """Void a products record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_products(self, record_id):
        """Delete a products record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_products(self, records, item_operation="create"):
        """Run one operation over many products records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "products", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

    def list_settings(self, limit=None, cursor=None):
        """List one page of settings records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_settings(self, limit=None):
        """Fetch every settings record, following cursors."""
        return list(self.iterate_settings(limit=limit))

    def iterate_settings(self, limit=None):
        """Yield every settings record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_settings(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_settings(self, record_id):
        """Get one settings record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_settings(self, record):
        """Create a settings record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_settings(self, record_id, record):
        """Update a settings record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_settings(self, record_id):
        """Void a settings record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_settings(self, record_id):
        """Delete a settings record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_settings(self, records, item_operation="create"):
        """Run one operation over many settings records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "settings", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

    def list_stores(self, limit=None, cursor=None):
        """List one page of stores records."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "list", consumer_id=self._consumer_id, limit=limit, cursor=cursor),
            consumer_id=self._consumer_id)

    def list_all_stores(self, limit=None):
        """Fetch every stores record, following cursors."""
        return list(self.iterate_stores(limit=limit))

    def iterate_stores(self, limit=None):
        """Yield every stores record across pages."""
        cursor = None
        seen = set()
        while True:
            page = self.list_stores(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    def get_stores(self, record_id):
        """Get one stores record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "get", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def create_stores(self, record):
        """Create a stores record. Writes carry an idempotency key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "create", consumer_id=self._consumer_id, record=record),
            consumer_id=self._consumer_id)

    def update_stores(self, record_id, record):
        """Update a stores record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "update", consumer_id=self._consumer_id, record=record,
            record_id=record_id), consumer_id=self._consumer_id)

    def void_stores(self, record_id):
        """Void a stores record by ID."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "void", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def delete_stores(self, record_id):
        """Delete a stores record by ID. Needs a delete-scoped API key."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "delete", consumer_id=self._consumer_id, record_id=record_id),
            consumer_id=self._consumer_id)

    def batch_stores(self, records, item_operation="create"):
        """Run one operation over many stores records in a single dispatch."""
        return self._client_call("dispatch", self._client._dispatch_body(
            "stores", "batch", consumer_id=self._consumer_id,
            extra={"records": records, "itemOperation": item_operation}),
            consumer_id=self._consumer_id)

