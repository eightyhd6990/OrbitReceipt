"""Run with python -m unittest test_receipt.py. All HTTP calls are mocked."""

import base64
import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import MagicMock, patch

if __package__:
    from . import receipt
else:
    import receipt


HASH = "abc01234" * 8
TO = "GA7QYNF7SOWQ3GLR2BGMZEHXAVIRZA4KVWLTJJFC7MGXUA74P7UJVSGZ"
FROM = "GCAXBKU3AKYJPLQ6PEJ6L47KOATCYCBJ2NFRGAK7FUUA2DCEUC265SU2"
ORDER = {"hash": HASH, "destination": TO, "amount": "1.25", "memo": "Tea-42"}
TX = {"id": HASH, "hash": HASH, "successful": True, "operation_count": 1,
      "memo_type": "text", "memo": "Tea-42", "memo_bytes": "VGVhLTQy"}
OP = {"transaction_hash": HASH, "transaction_successful": True, "type": "payment",
      "type_i": 1, "asset_type": "native", "from": FROM, "source_account": FROM,
      "to": TO, "amount": "1.2500000"}


class VerifyTests(unittest.TestCase):
    def reject(self, tx=TX, ops=None, expected=ORDER):
        result = receipt.verify(tx, [OP] if ops is None else ops, expected)
        self.assertIs(result["ok"], False)
        self.assertTrue(result["reasons"])

    def test_exact_match(self):
        self.assertEqual(receipt.verify(TX, [OP], ORDER), {"ok": True, "reasons": []})
        self.assertTrue(receipt.verify(TX, [OP], dict(ORDER, hash=HASH.upper()))["ok"])

    def test_invalid_orders(self):
        for key, values in {
            "hash": ("a" * 63, "a" * 65, HASH + "/x", "z" * 64, None, 123),
            "destination": (TO[:-1] + "A", "S" + TO[1:], TO.lower(), "G" * 56, None),
            "memo": ("", "a" * 29, "é" * 15, 42, None, "\ud800"),
        }.items():
            for value in values:
                with self.subTest(key=key, value=value):
                    self.reject(expected={**ORDER, key: value})

    def test_exact_utf8_bytes(self):
        text = "é" * 14
        order = dict(ORDER, memo=text)
        tx = dict(TX, memo=text, memo_bytes=base64.b64encode(text.encode()).decode())
        self.assertTrue(receipt.verify(tx, [OP], order)["ok"])
        self.reject(tx=dict(tx, memo_bytes="AAAA"), expected=order)
        self.reject(tx=dict(tx, memo="e\u0301" * 14), expected=order)

    def test_amount_boundaries_and_no_rounding(self):
        for amount in ("0.0000001", "922337203685.4775807"):
            self.assertTrue(receipt.verify(TX, [dict(OP, amount=amount)],
                                           dict(ORDER, amount=amount))["ok"])
        for amount in ("0", "0.0", "-1", "+1.25", "1e2", "01.25", "1.25000000",
                       "922337203685.4775808", "NaN", " 1.25", "１.25", 1.25, None, True):
            with self.subTest(amount=amount):
                self.reject(ops=[dict(OP, amount=amount)], expected=dict(ORDER, amount=amount))
                self.reject(ops=[dict(OP, amount=amount)])
        self.reject(ops=[dict(OP, amount="1.2500001")])
        self.reject(ops=[dict(OP, amount="1.2499999")])

    def test_wrong_or_unsuccessful_transaction(self):
        for key, value in [
            ("id", "1" * 64), ("hash", "2" * 64), ("successful", 1),
            ("successful", False), ("operation_count", True), ("operation_count", 2),
            ("memo_type", "id"), ("memo", "tea-42"), ("memo", "Tea-42 "),
        ]:
            with self.subTest(key=key, value=value):
                self.reject(tx={**TX, key: value})

    def test_no_path_issued_asset_muxed_or_self_payments(self):
        for changes in [
            {"type": "path_payment_strict_receive"}, {"type": "path_payment_strict_send"},
            {"type_i": 2}, {"type_i": True}, {"transaction_hash": "a" * 64},
            {"transaction_successful": False}, {"transaction_successful": 1},
            {"asset_type": "credit_alphanum4", "asset_code": "XLM"},
            {"asset_issuer": FROM}, {"asset_code": "XLM"}, {"to_muxed": "M..."},
            {"to_muxed_id": "1"}, {"to": FROM}, {"source_account": TO},
            {"from": TO, "source_account": TO}, {"from": "invalid"},
        ]:
            with self.subTest(changes=changes):
                self.reject(ops=[{**OP, **changes}])

    def test_missing_fields_and_unexpected_shapes(self):
        for key in ("hash", "memo", "memo_type", "successful", "operation_count"):
            self.reject(tx={k: v for k, v in TX.items() if k != key})
        for key in OP.keys() - {"source_account"}:
            self.reject(ops=[{k: v for k, v in OP.items() if k != key}])
        for ops in ([], [None], [OP, OP], [1], {}, "bad", (OP,)):
            self.reject(ops=ops)
        self.reject(tx=None)
        self.reject(expected=None)
        self.assertFalse(receipt.verify(TX, None, ORDER)["ok"])


def response(body, status=200):
    reply = MagicMock(status=status)
    reply.read.return_value = body if isinstance(body, bytes) else json.dumps(body).encode()
    return reply


class FetchTests(unittest.TestCase):
    def setUp(self):
        patcher = patch.object(receipt.http.client, "HTTPSConnection")
        self.connect = patcher.start()
        self.addCleanup(patcher.stop)
        self.connection = self.connect.return_value

    def test_fixed_testnet_get_only(self):
        self.connection.getresponse.side_effect = [
            response(TX), response({"_embedded": {"records": [OP]}})]
        self.assertEqual(receipt.fetch_receipt(HASH.upper()), (TX, [OP]))
        self.assertEqual(self.connect.call_count, 2)
        for call in self.connect.call_args_list:
            self.assertEqual(call.args, ("horizon-testnet.stellar.org",))
            self.assertGreater(call.kwargs["timeout"], 0)
        self.assertEqual([c.args for c in self.connection.request.call_args_list], [
            ("GET", "/transactions/" + HASH),
            ("GET", "/transactions/" + HASH + "/operations?limit=2"),
        ])
        self.assertEqual(self.connection.close.call_count, 2)

    def test_no_network_for_bad_hash(self):
        for value in ("/../", "https://example.invalid", HASH + "?x=1", HASH + "\n"):
            with self.assertRaises(ValueError):
                receipt.fetch_receipt(value)
        self.connect.assert_not_called()

    def test_bad_http_json_or_redirect(self):
        for bad in (response({}, 302), response({}, 404), response({}, 429),
                    response(b"{"), response(b'{"a":1,"a":2}'), response([]),
                    response(b" " * (receipt.MAX_BODY + 1)), TimeoutError()):
            self.connection.getresponse.side_effect = [bad]
            with self.assertRaises(RuntimeError):
                receipt.fetch_receipt(HASH)
        self.connection.getresponse.side_effect = [response(TX), response({"_embedded": {}})]
        with self.assertRaises(RuntimeError):
            receipt.fetch_receipt(HASH)

    def test_cli_match_mismatch_and_input_error(self):
        for memo, code in (("Tea-42", 0), ("other", 1), ("", 2)):
            args = ["--hash", HASH, "--destination", TO, "--memo", memo, "--amount", "1.25"]
            with patch.object(receipt, "fetch_receipt", return_value=(TX, [OP])) as fetch:
                with redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(receipt.main(args), code)
                self.assertEqual(json.loads(out.getvalue())["ok"], code == 0)
                if code == 2:
                    fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
