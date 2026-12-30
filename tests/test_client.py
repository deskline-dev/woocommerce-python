import hashlib
import hmac
import json
import time
import unittest

from deskline_woocommerce import (
    DesklineError,
    DesklineWoocommerceClient,
    verify_webhook_signature,
)


def make_client(responder):
    calls = []

    def transport(method, url, headers, body, timeout):
        calls.append({"method": method, "url": url, "headers": headers,
                      "body": json.loads(body) if body else None})
        status, payload = responder(url, method, calls[-1]["body"], len(calls))
        return status, {"x-request-id": "req_test"}, json.dumps(payload).encode()

    client = DesklineWoocommerceClient(
api_key="sk_" + "test", transport=transport)
    return client, calls


class ClientTests(unittest.TestCase):
    def test_requires_api_key(self):
        import os
        saved = os.environ.pop("DESKLINE_API_KEY", None)
        try:
            with self.assertRaises(ValueError):
                DesklineWoocommerceClient(transport=lambda *a: (200, {}, b"{}"))
        finally:
            if saved:
                os.environ["DESKLINE_API_KEY"] = saved

    def test_list_dispatches_with_service_and_bearer(self):
        client, calls = make_client(
            lambda url, m, body, n: (200, {"data": [{"id": "1", "name": "Acme"}],
                                           "pagination": {"nextCursor": None, "hasMore": False}}))
        page = client.for_consumer("cons_1").list_customers(limit=10)
        self.assertEqual(page["data"][0]["name"], "Acme")
        self.assertIn("/v1/platform/dispatch", calls[0]["url"])
        self.assertEqual(calls[0]["headers"]["authorization"], "Bearer " + "sk_test")
        self.assertEqual(calls[0]["headers"]["x-deskline-service-id"], "woocommerce")
        self.assertEqual(calls[0]["body"]["serviceId"], "woocommerce")
        self.assertEqual(calls[0]["body"]["resource"], "customers")
        self.assertEqual(calls[0]["body"]["operation"], "list")
        self.assertEqual(calls[0]["body"]["consumerId"], "cons_1")

    def test_auto_pagination_follows_cursors(self):
        def responder(url, m, body, n):
            if body.get("cursor") == "c2":
                return 200, {"data": [{"id": "2"}], "pagination": {"nextCursor": None, "hasMore": False}}
            return 200, {"data": [{"id": "1"}], "pagination": {"nextCursor": "c2", "hasMore": True}}

        client, _ = make_client(responder)
        records = client.for_consumer("c").list_all_customers()
        self.assertEqual([r["id"] for r in records], ["1", "2"])

    def test_create_sends_idempotency_key(self):
        client, calls = make_client(lambda url, m, body, n: (200, {"id": "9"}))
        client.for_consumer("c").create_customers({"name": "New"})
        self.assertTrue(calls[0]["headers"].get("idempotency-key"))
        self.assertEqual(calls[0]["method"], "POST")

    def test_error_envelope(self):
        client, _ = make_client(
            lambda url, m, body, n: (404, {"error": {"code": "NOT_FOUND",
                "message": "No such record.", "fix": "Check the ID.",
                "guideUrl": "/help/not-found",
                "details": {"requestId": "req_1"}}}))
        with self.assertRaises(DesklineError) as ctx:
            client.for_consumer("c").get_customers("nope")
        self.assertEqual(ctx.exception.status, 404)
        self.assertEqual(ctx.exception.code, "NOT_FOUND")
        self.assertEqual(ctx.exception.request_id, "req_1")

    def test_webhook_signature(self):
        secret = "whsec_test"
        body = json.dumps({"id": "evt_1"})
        t = int(time.time())
        sig = hmac.new(secret.encode(), ("%d." % t).encode() + body.encode(),
                       hashlib.sha256).hexdigest()
        self.assertTrue(verify_webhook_signature(secret, body, "t=%d,v1=%s" % (t, sig)))
        self.assertFalse(verify_webhook_signature(secret, body, "t=%d,v1=%s" % (t, "0" * 64)))


if __name__ == "__main__":
    unittest.main()
