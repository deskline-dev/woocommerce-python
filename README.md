# woocommerce-python

### WooCommerce real-time API for Node.js, Python, and REST

[Website](https://deskline.dev) - [Docs](https://deskline.dev/docs) - [API reference](api.md)

Deskline gives your application live access to WooCommerce, an ecommerce
service, through one API. Records are read and written against the
connected WooCommerce account as it changes. There is no synced copy and
no cache layer between you and WooCommerce: a list call returns what the
account holds right now.

This repository is the Deskline **Python** library, for
Python 3.9 and later. For Node.js, see
[woocommerce-node](https://github.com/deskline-dev/woocommerce-node).

Connecting an account uses OAuth 2.0, handled on a Deskline-hosted
connect page (Vault). Your customer authorizes their own WooCommerce
account there; your application only ever holds a Deskline API key.

## MCP server

Deskline hosts an MCP server your AI tools can call directly:

```
https://deskline.dev/mcp
```

The read-only variant, `https://deskline.dev/mcp/read-only`, refuses
writes. Sign-in is OAuth in the browser, so no API key is copied into
the AI tool. The MCP server calls the same Deskline API, so WooCommerce
is available to your AI tools through your connected accounts.

## Installation

```sh
pip install deskline-woocommerce
```

Not on PyPI yet in this first release line: install from the
repository checkout with `pip install .`. The library has **zero
runtime dependencies**; it is built on the Python standard library
only.

## Usage

```python
import os

from deskline_woocommerce import DesklineWoocommerceClient

client = DesklineWoocommerceClient(
    api_key=os.environ["DESKLINE_API_KEY"],
)

# One end user per customer, then a hosted connect session so they
# can link their WooCommerce account in the browser.
end_user = client.create_end_user({"name": "Acme Co"})
session = client.create_auth_session({"endUserId": end_user["id"]})
print("Send your customer here:", session["url"])

# Once the account is connected, bind the client to that end user.
api = client.for_consumer(end_user["id"])

# Auto-pagination: this walks every page for you.
for record in api.iterate_customers(limit=50):
    print(record["id"])

created = api.create_customers({
    # fields for a new customers record
})
print("created", created["id"])
```

Every call takes the end user from the bound client, so a call
cannot land in the wrong customer's WooCommerce account.

## What is covered

- **6 resources**: customers, listing, orders, products, settings, stores. Operations per resource are listed in [api.md](api.md).

Plus, shared by every Deskline connector:

- **Hosted connect**: end users and auth sessions, so your customers
  connect WooCommerce through a Deskline-hosted page.
- **Webhooks** with signed deliveries, plus a signature verification
  helper in this package.
- **Batch** dispatch where the coverage data lists it: one operation
  over many records in a single call, with per-item results.
- **Custom requests**: call unified dispatch directly for anything
  the typed surface does not model yet.

## Handling errors

Every error uses one envelope, and this library raises it as a
`DesklineError` with `status`, `code`, `message`, `fix`, `guideUrl`,
and `requestId` fields (Python uses `guide_url` and `request_id`).
Network failures raise `APIConnectionError`, and timeouts raise
`APIConnectionTimeoutError`.

### Retries

Reads are retried up to 2 times by default with exponential backoff.
Writes are retried only when they carry an idempotency key, and this
client attaches one to every write automatically unless you opt out,
so a retried write cannot create a duplicate record. Configure with
`maxRetries` on the client or per request. Statuses retried: 429,
502, 503, 504, plus connection errors.

### Timeouts

Requests time out after 60 seconds by default, matching the Deskline
unified API. Set the timeout on the client or per request to change
it. A timed-out request raises `APIConnectionTimeoutError` and
follows the same retry rules.

## Auto-pagination

List methods return one page plus a cursor when more records exist.
Use the list-all or iterate helpers to walk every page. Iteration
stops on an empty page or a repeated cursor, so it cannot loop
forever.

## Advanced usage

### Custom requests

Call `dispatch` on the client with any resource and operation from
[api.md](api.md) to reach operations that do not have a typed
wrapper yet. Scopes follow the operation: read needs
`<resource>:read`, create, update and void need `<resource>:write`,
and delete needs `<resource>:delete`. This client sends all three
scopes on dispatch calls.

### Updates and deletes

Updates and deletes name the record by ID in the dispatch body.
Deletes need a delete-scoped Deskline API key; the API refuses them
with a typed error when the key lacks the scope.

## Versioning

This library follows semantic versioning. The version is managed by
release-please; see [CHANGELOG.md](CHANGELOG.md).

## Requirements

Python 3.9 or later.

## Contributing

See [CONTRIBUTING.md](CONTRIBUTING.md). Most of this library is
generated from the Deskline coverage data and the bundled
[openapi.json](openapi.json) spec subset for this connector;
hand-written code lives in the client core.

## License

Apache License 2.0. See [LICENSE](LICENSE). This license covers this
client library and the bundled API specification only. The Deskline
service itself is a hosted product and is not part of this repository.
