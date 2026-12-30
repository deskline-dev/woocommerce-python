"""Async Deskline WooCommerce client.

Zero runtime dependencies: the client uses ``urllib.request`` from
the standard library, and the async client runs the same transport in an executor unless you pass your own async transport.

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

import asyncio


class AsyncDesklineWoocommerceClient(_Base):
    """Async Deskline client for WooCommerce."""

    def __init__(self, *args, async_transport=None, async_sleep=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.async_transport = async_transport
        self.async_sleep = async_sleep or asyncio.sleep

    async def request(self, method, path, body=None, extra_headers=None,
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
                if self.async_transport is not None:
                    status, resp_headers, raw = await self.async_transport(
                        method.upper(), self.base_url + path, headers, payload,
                        self.timeout_seconds)
                else:
                    loop = asyncio.get_running_loop()
                    status, resp_headers, raw = await loop.run_in_executor(
                        None,
                        lambda: self.transport(
                            method.upper(), self.base_url + path, headers,
                            payload, self.timeout_seconds),
                    )
            except Exception as err:
                last_error = APIConnectionError("Deskline request did not complete.")
                last_error.__cause__ = err
                if not safe or attempt == self.max_retries:
                    raise last_error
                await self.async_sleep(self._backoff(attempt, None))
                continue
            try:
                return _parse(status, resp_headers, raw)
            except DesklineError as err:
                last_error = err
                if not safe or status not in _RETRYABLE_STATUSES or attempt == self.max_retries:
                    raise
                await self.async_sleep(self._backoff(attempt, resp_headers))
        raise last_error if last_error else RuntimeError("Request failed.")

    async def health(self):
        return await self.request("GET", "/health")

    async def dispatch(self, resource, operation, consumer_id=None, **fields):
        """One unified dispatch call for WooCommerce."""
        body = self._dispatch_body(resource, operation, consumer_id=consumer_id,
                                   **fields)
        return await self.request(
            "POST", "/v1/platform/dispatch", body,
            extra_headers=self._dispatch_headers(consumer_id))

    def for_consumer(self, consumer_id):
        return AsyncBoundWoocommerceConsumer(self, consumer_id)

    async def create_end_user(self, input_data):
        return await self.request("POST", "/v1/end-users", dict(input_data))

    async def create_auth_session(self, input_data):
        return await self.request("POST", "/v1/auth-sessions", dict(input_data))

    async def list_customers(self, consumer_id=None, limit=None, cursor=None):
        """List one page of customers records."""
        return await self.dispatch("customers", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_customers(self, consumer_id=None, limit=None):
        """Fetch every customers record, following cursors."""
        out = []
        async for item in self.iterate_customers(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_customers(self, consumer_id=None, limit=None):
        """Yield every customers record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_customers(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_customers(self, record_id, consumer_id=None):
        """Get one customers record by ID."""
        return await self.dispatch("customers", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_customers(self, record, consumer_id=None):
        """Create a customers record."""
        return await self.dispatch("customers", "create", consumer_id=consumer_id, record=record)

    async def update_customers(self, record_id, record, consumer_id=None):
        """Update a customers record by ID."""
        return await self.dispatch("customers", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_customers(self, record_id, consumer_id=None):
        """Void a customers record by ID."""
        return await self.dispatch("customers", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_customers(self, record_id, consumer_id=None):
        """Delete a customers record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("customers", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_customers(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many customers records in a single dispatch."""
        return await self.dispatch("customers", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_listing(self, consumer_id=None, limit=None, cursor=None):
        """List one page of listing records."""
        return await self.dispatch("listing", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_listing(self, consumer_id=None, limit=None):
        """Fetch every listing record, following cursors."""
        out = []
        async for item in self.iterate_listing(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_listing(self, consumer_id=None, limit=None):
        """Yield every listing record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_listing(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_listing(self, record_id, consumer_id=None):
        """Get one listing record by ID."""
        return await self.dispatch("listing", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_listing(self, record, consumer_id=None):
        """Create a listing record."""
        return await self.dispatch("listing", "create", consumer_id=consumer_id, record=record)

    async def update_listing(self, record_id, record, consumer_id=None):
        """Update a listing record by ID."""
        return await self.dispatch("listing", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_listing(self, record_id, consumer_id=None):
        """Void a listing record by ID."""
        return await self.dispatch("listing", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_listing(self, record_id, consumer_id=None):
        """Delete a listing record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("listing", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_listing(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many listing records in a single dispatch."""
        return await self.dispatch("listing", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_orders(self, consumer_id=None, limit=None, cursor=None):
        """List one page of orders records."""
        return await self.dispatch("orders", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_orders(self, consumer_id=None, limit=None):
        """Fetch every orders record, following cursors."""
        out = []
        async for item in self.iterate_orders(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_orders(self, consumer_id=None, limit=None):
        """Yield every orders record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_orders(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_orders(self, record_id, consumer_id=None):
        """Get one orders record by ID."""
        return await self.dispatch("orders", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_orders(self, record, consumer_id=None):
        """Create a orders record."""
        return await self.dispatch("orders", "create", consumer_id=consumer_id, record=record)

    async def update_orders(self, record_id, record, consumer_id=None):
        """Update a orders record by ID."""
        return await self.dispatch("orders", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_orders(self, record_id, consumer_id=None):
        """Void a orders record by ID."""
        return await self.dispatch("orders", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_orders(self, record_id, consumer_id=None):
        """Delete a orders record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("orders", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_orders(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many orders records in a single dispatch."""
        return await self.dispatch("orders", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_products(self, consumer_id=None, limit=None, cursor=None):
        """List one page of products records."""
        return await self.dispatch("products", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_products(self, consumer_id=None, limit=None):
        """Fetch every products record, following cursors."""
        out = []
        async for item in self.iterate_products(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_products(self, consumer_id=None, limit=None):
        """Yield every products record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_products(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_products(self, record_id, consumer_id=None):
        """Get one products record by ID."""
        return await self.dispatch("products", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_products(self, record, consumer_id=None):
        """Create a products record."""
        return await self.dispatch("products", "create", consumer_id=consumer_id, record=record)

    async def update_products(self, record_id, record, consumer_id=None):
        """Update a products record by ID."""
        return await self.dispatch("products", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_products(self, record_id, consumer_id=None):
        """Void a products record by ID."""
        return await self.dispatch("products", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_products(self, record_id, consumer_id=None):
        """Delete a products record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("products", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_products(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many products records in a single dispatch."""
        return await self.dispatch("products", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_settings(self, consumer_id=None, limit=None, cursor=None):
        """List one page of settings records."""
        return await self.dispatch("settings", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_settings(self, consumer_id=None, limit=None):
        """Fetch every settings record, following cursors."""
        out = []
        async for item in self.iterate_settings(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_settings(self, consumer_id=None, limit=None):
        """Yield every settings record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_settings(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_settings(self, record_id, consumer_id=None):
        """Get one settings record by ID."""
        return await self.dispatch("settings", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_settings(self, record, consumer_id=None):
        """Create a settings record."""
        return await self.dispatch("settings", "create", consumer_id=consumer_id, record=record)

    async def update_settings(self, record_id, record, consumer_id=None):
        """Update a settings record by ID."""
        return await self.dispatch("settings", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_settings(self, record_id, consumer_id=None):
        """Void a settings record by ID."""
        return await self.dispatch("settings", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_settings(self, record_id, consumer_id=None):
        """Delete a settings record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("settings", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_settings(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many settings records in a single dispatch."""
        return await self.dispatch("settings", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_stores(self, consumer_id=None, limit=None, cursor=None):
        """List one page of stores records."""
        return await self.dispatch("stores", "list", consumer_id=consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_stores(self, consumer_id=None, limit=None):
        """Fetch every stores record, following cursors."""
        out = []
        async for item in self.iterate_stores(consumer_id=consumer_id, limit=limit):
            out.append(item)
        return out

    async def iterate_stores(self, consumer_id=None, limit=None):
        """Yield every stores record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_stores(consumer_id=consumer_id, limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_stores(self, record_id, consumer_id=None):
        """Get one stores record by ID."""
        return await self.dispatch("stores", "get", consumer_id=consumer_id, record_id=record_id)

    async def create_stores(self, record, consumer_id=None):
        """Create a stores record."""
        return await self.dispatch("stores", "create", consumer_id=consumer_id, record=record)

    async def update_stores(self, record_id, record, consumer_id=None):
        """Update a stores record by ID."""
        return await self.dispatch("stores", "update", consumer_id=consumer_id, record_id=record_id, record=record)

    async def void_stores(self, record_id, consumer_id=None):
        """Void a stores record by ID."""
        return await self.dispatch("stores", "void", consumer_id=consumer_id, record_id=record_id)

    async def delete_stores(self, record_id, consumer_id=None):
        """Delete a stores record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("stores", "delete", consumer_id=consumer_id, record_id=record_id)

    async def batch_stores(self, records, item_operation="create", consumer_id=None):
        """Run one operation over many stores records in a single dispatch."""
        return await self.dispatch("stores", "batch", consumer_id=consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})


class AsyncBoundWoocommerceConsumer:
    """An async WooCommerce client bound to one end user (consumer)."""

    def __init__(self, client, consumer_id):
        self._client = client
        self._consumer_id = consumer_id

    async def dispatch(self, resource, operation, **fields):
        return await self._client.dispatch(
            resource, operation, consumer_id=self._consumer_id, **fields)

    async def list_customers(self, limit=None, cursor=None):
        """List one page of customers records."""
        return await self.dispatch("customers", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_customers(self, limit=None):
        """Fetch every customers record, following cursors."""
        out = []
        async for item in self.iterate_customers(limit=limit):
            out.append(item)
        return out

    async def iterate_customers(self, limit=None):
        """Yield every customers record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_customers(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_customers(self, record_id):
        """Get one customers record by ID."""
        return await self.dispatch("customers", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_customers(self, record):
        """Create a customers record."""
        return await self.dispatch("customers", "create", consumer_id=self._consumer_id, record=record)

    async def update_customers(self, record_id, record):
        """Update a customers record by ID."""
        return await self.dispatch("customers", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_customers(self, record_id):
        """Void a customers record by ID."""
        return await self.dispatch("customers", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_customers(self, record_id):
        """Delete a customers record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("customers", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_customers(self, records, item_operation="create"):
        """Run one operation over many customers records in a single dispatch."""
        return await self.dispatch("customers", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_listing(self, limit=None, cursor=None):
        """List one page of listing records."""
        return await self.dispatch("listing", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_listing(self, limit=None):
        """Fetch every listing record, following cursors."""
        out = []
        async for item in self.iterate_listing(limit=limit):
            out.append(item)
        return out

    async def iterate_listing(self, limit=None):
        """Yield every listing record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_listing(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_listing(self, record_id):
        """Get one listing record by ID."""
        return await self.dispatch("listing", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_listing(self, record):
        """Create a listing record."""
        return await self.dispatch("listing", "create", consumer_id=self._consumer_id, record=record)

    async def update_listing(self, record_id, record):
        """Update a listing record by ID."""
        return await self.dispatch("listing", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_listing(self, record_id):
        """Void a listing record by ID."""
        return await self.dispatch("listing", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_listing(self, record_id):
        """Delete a listing record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("listing", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_listing(self, records, item_operation="create"):
        """Run one operation over many listing records in a single dispatch."""
        return await self.dispatch("listing", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_orders(self, limit=None, cursor=None):
        """List one page of orders records."""
        return await self.dispatch("orders", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_orders(self, limit=None):
        """Fetch every orders record, following cursors."""
        out = []
        async for item in self.iterate_orders(limit=limit):
            out.append(item)
        return out

    async def iterate_orders(self, limit=None):
        """Yield every orders record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_orders(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_orders(self, record_id):
        """Get one orders record by ID."""
        return await self.dispatch("orders", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_orders(self, record):
        """Create a orders record."""
        return await self.dispatch("orders", "create", consumer_id=self._consumer_id, record=record)

    async def update_orders(self, record_id, record):
        """Update a orders record by ID."""
        return await self.dispatch("orders", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_orders(self, record_id):
        """Void a orders record by ID."""
        return await self.dispatch("orders", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_orders(self, record_id):
        """Delete a orders record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("orders", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_orders(self, records, item_operation="create"):
        """Run one operation over many orders records in a single dispatch."""
        return await self.dispatch("orders", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_products(self, limit=None, cursor=None):
        """List one page of products records."""
        return await self.dispatch("products", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_products(self, limit=None):
        """Fetch every products record, following cursors."""
        out = []
        async for item in self.iterate_products(limit=limit):
            out.append(item)
        return out

    async def iterate_products(self, limit=None):
        """Yield every products record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_products(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_products(self, record_id):
        """Get one products record by ID."""
        return await self.dispatch("products", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_products(self, record):
        """Create a products record."""
        return await self.dispatch("products", "create", consumer_id=self._consumer_id, record=record)

    async def update_products(self, record_id, record):
        """Update a products record by ID."""
        return await self.dispatch("products", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_products(self, record_id):
        """Void a products record by ID."""
        return await self.dispatch("products", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_products(self, record_id):
        """Delete a products record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("products", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_products(self, records, item_operation="create"):
        """Run one operation over many products records in a single dispatch."""
        return await self.dispatch("products", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_settings(self, limit=None, cursor=None):
        """List one page of settings records."""
        return await self.dispatch("settings", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_settings(self, limit=None):
        """Fetch every settings record, following cursors."""
        out = []
        async for item in self.iterate_settings(limit=limit):
            out.append(item)
        return out

    async def iterate_settings(self, limit=None):
        """Yield every settings record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_settings(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_settings(self, record_id):
        """Get one settings record by ID."""
        return await self.dispatch("settings", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_settings(self, record):
        """Create a settings record."""
        return await self.dispatch("settings", "create", consumer_id=self._consumer_id, record=record)

    async def update_settings(self, record_id, record):
        """Update a settings record by ID."""
        return await self.dispatch("settings", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_settings(self, record_id):
        """Void a settings record by ID."""
        return await self.dispatch("settings", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_settings(self, record_id):
        """Delete a settings record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("settings", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_settings(self, records, item_operation="create"):
        """Run one operation over many settings records in a single dispatch."""
        return await self.dispatch("settings", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

    async def list_stores(self, limit=None, cursor=None):
        """List one page of stores records."""
        return await self.dispatch("stores", "list", consumer_id=self._consumer_id,
                                   limit=limit, cursor=cursor)

    async def list_all_stores(self, limit=None):
        """Fetch every stores record, following cursors."""
        out = []
        async for item in self.iterate_stores(limit=limit):
            out.append(item)
        return out

    async def iterate_stores(self, limit=None):
        """Yield every stores record across pages."""
        cursor = None
        seen = set()
        while True:
            page = await self.list_stores(limit=limit, cursor=cursor)
            data = page.get("data") or []
            for item in data:
                yield item
            pagination = page.get("pagination") or {}
            cursor = pagination.get("nextCursor") or page.get("nextCursor")
            if not data or not cursor or cursor in seen:
                return
            seen.add(cursor)

    async def get_stores(self, record_id):
        """Get one stores record by ID."""
        return await self.dispatch("stores", "get", consumer_id=self._consumer_id, record_id=record_id)

    async def create_stores(self, record):
        """Create a stores record."""
        return await self.dispatch("stores", "create", consumer_id=self._consumer_id, record=record)

    async def update_stores(self, record_id, record):
        """Update a stores record by ID."""
        return await self.dispatch("stores", "update", consumer_id=self._consumer_id, record_id=record_id, record=record)

    async def void_stores(self, record_id):
        """Void a stores record by ID."""
        return await self.dispatch("stores", "void", consumer_id=self._consumer_id, record_id=record_id)

    async def delete_stores(self, record_id):
        """Delete a stores record by ID. Needs a delete-scoped API key."""
        return await self.dispatch("stores", "delete", consumer_id=self._consumer_id, record_id=record_id)

    async def batch_stores(self, records, item_operation="create"):
        """Run one operation over many stores records in a single dispatch."""
        return await self.dispatch("stores", "batch", consumer_id=self._consumer_id,
                                   extra={"records": records, "itemOperation": item_operation})

