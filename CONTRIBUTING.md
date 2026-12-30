# Contributing

## Setup

```sh
pip install .
```

## Tests

```sh
python -m unittest discover -s tests
```

Tests run against a fake transport and need no Deskline account and
no WooCommerce account.

## Generated code

The per-resource wrapper methods in `src/deskline_woocommerce/client.py` and
`src/deskline_woocommerce/async_client.py`, and the bundled `openapi.json`, come
from the Deskline coverage data for this connector. When the API
changes, regenerate from the new coverage data instead of editing
generated methods by hand.

## Releases

Releases are cut by release-please from conventional commits on
`main`. Do not bump versions by hand.
