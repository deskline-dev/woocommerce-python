# WooCommerce API reference

All WooCommerce calls go through Deskline unified dispatch:

```
POST /v1/platform/dispatch
{ "serviceId": "woocommerce", "category": "ecommerce",
  "resource": "<resource>", "operation": "<operation>",
  "consumerId": "<end user id>", "record": { }, "id": "<record id>",
  "limit": 25, "cursor": "<cursor>", "scopes": ["<resource>:read"] }
```

List responses carry `data` plus a `pagination` block with
`nextCursor` and `hasMore`. Errors use the shared Deskline
envelope: `code`, `message`, `fix`, `guideUrl`, and `details`
with a `requestId`.

## Resources

### customers

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_customers(limit=, cursor=), list_all_customers(), iterate_customers()` |
| get | `get_customers(record_id)` |
| create | `create_customers(record)` |
| update | `update_customers(record_id, record)` |
| void | `void_customers(record_id)` |
| delete | `delete_customers(record_id)` |
| batch | `batch_customers(records, item_operation=)` |

### listing

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_listing(limit=, cursor=), list_all_listing(), iterate_listing()` |
| get | `get_listing(record_id)` |
| create | `create_listing(record)` |
| update | `update_listing(record_id, record)` |
| void | `void_listing(record_id)` |
| delete | `delete_listing(record_id)` |
| batch | `batch_listing(records, item_operation=)` |

### orders

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_orders(limit=, cursor=), list_all_orders(), iterate_orders()` |
| get | `get_orders(record_id)` |
| create | `create_orders(record)` |
| update | `update_orders(record_id, record)` |
| void | `void_orders(record_id)` |
| delete | `delete_orders(record_id)` |
| batch | `batch_orders(records, item_operation=)` |

### products

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_products(limit=, cursor=), list_all_products(), iterate_products()` |
| get | `get_products(record_id)` |
| create | `create_products(record)` |
| update | `update_products(record_id, record)` |
| void | `void_products(record_id)` |
| delete | `delete_products(record_id)` |
| batch | `batch_products(records, item_operation=)` |

### settings

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_settings(limit=, cursor=), list_all_settings(), iterate_settings()` |
| get | `get_settings(record_id)` |
| create | `create_settings(record)` |
| update | `update_settings(record_id, record)` |
| void | `void_settings(record_id)` |
| delete | `delete_settings(record_id)` |
| batch | `batch_settings(records, item_operation=)` |

### stores

Operations: list, get, create, update, void, delete and batch.
Custom fields: lossless.

| Operation | Client method |
| --- | --- |
| list | `list_stores(limit=, cursor=), list_all_stores(), iterate_stores()` |
| get | `get_stores(record_id)` |
| create | `create_stores(record)` |
| update | `update_stores(record_id, record)` |
| void | `void_stores(record_id)` |
| delete | `delete_stores(record_id)` |
| batch | `batch_stores(records, item_operation=)` |

## Platform endpoints this client also uses

| Endpoint | Purpose |
| --- | --- |
| POST /v1/platform/dispatch | Every resource operation above |
| GET /v1/platform/coverage | Live coverage list for all connectors |
| GET /v1/end-users, POST /v1/end-users | End users for hosted connect |
| POST /v1/auth-sessions | Hosted connect sessions |
| GET /v1/webhook-endpoints, POST /v1/webhook-endpoints | Webhook endpoints |
| GET /health | Service health |
