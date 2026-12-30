"""Quickstart: list customers from a connected WooCommerce account.

Run with DESKLINE_API_KEY set and an end user ID:
    python examples/quickstart.py cons_...
"""

import sys

from deskline_woocommerce import DesklineWoocommerceClient


def main() -> None:
    client = DesklineWoocommerceClient()
    api = client.for_consumer(sys.argv[1])
    for record in api.iterate_customers(limit=50):
        print(record["id"])


if __name__ == "__main__":
    main()
