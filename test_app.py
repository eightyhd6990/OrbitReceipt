import copy
import unittest
from concurrent.futures import ThreadPoolExecutor
from app import Orders
from test_receipt import TX, OP, ORDER


def sample(txid):
    return dict(TX, hash=txid, id=txid), [dict(OP, transaction_hash=txid)]


class DemoClaims(unittest.TestCase):
    def test_check_is_read_only(self):
        store = Orders()
        self.assertTrue(store.check(ORDER, False, sample)["ok"])
        self.assertTrue(store.check(ORDER, True, sample)["recorded"])
        self.assertFalse(store.check(ORDER, True, sample)["ok"])

    def test_reject_invalid_attempt_without_using_order(self):
        store = Orders()
        wrong = dict(ORDER, amount="1.20")
        self.assertFalse(store.check(wrong, True, sample)["recorded"])
        self.assertTrue(store.check(ORDER, True, sample)["ok"])

    def test_another_receipt_does_not_reopen_order(self):
        store = Orders()
        self.assertTrue(store.check(ORDER, True, sample)["ok"])
        self.assertFalse(store.check(dict(ORDER, hash="1"*64), True, sample)["ok"])

    def test_concurrent_claims(self):
        store = Orders()
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(lambda _: store.check(copy.copy(ORDER), True, sample), range(40)))
        self.assertEqual(1, sum(r["recorded"] for r in results))
        self.assertEqual(1, sum(r["ok"] for r in results))

