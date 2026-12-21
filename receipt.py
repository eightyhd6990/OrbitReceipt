"""Reconcile a one-operation XLM payment on Stellar TESTNET. No wallet required.

    python receipt.py --hash HEX --destination G... --amount 1.25 --memo ORDER-42

Prints JSON. Exit 0 means match, 1 means mismatch, 2 means bad input or a
failed lookup. Each CLI invocation is independent. A merchant must persist
unique order memos and atomically mark hashes used before fulfilling orders.
Only fetch_receipt contacts Horizon. verify checks supplied data, not its origin.
"""

import argparse
import base64
import binascii
import http.client
import json
import re


HOST = "horizon-testnet.stellar.org"
MAX_BODY = 1024 * 1024


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch(r"[a-fA-F0-9]{64}", value):
        raise ValueError("Expected a 64-digit hexadecimal transaction hash.")
    return value.lower()


def _account(value):
    # SEP-23 public Ed25519 StrKey: version, 32 bytes, CRC16-XModem (little endian).
    if not isinstance(value, str) or not re.fullmatch(r"G[A-Z2-7]{55}", value):
        return False
    raw = base64.b32decode(value)
    return raw[0] == 6 << 3 and raw[-2:] == binascii.crc_hqx(raw[:-2], 0).to_bytes(2, "little")


def _stroops(value):
    if not isinstance(value, str) or not re.fullmatch(r"(?:0|[1-9][0-9]{0,11})(?:\.[0-9]{1,7})?", value):
        raise ValueError("Use a decimal XLM string with at most seven fractional digits.")
    whole, _, fraction = value.partition(".")
    amount = int(whole) * 10_000_000 + int(fraction.ljust(7, "0"))
    if not 0 < amount < 2**63:
        raise ValueError("XLM amount must be positive and fit in signed 64-bit stroops.")
    return amount


def validate_expected(expected):
    """Reject invalid order data locally, before any public lookup."""
    if not isinstance(expected, dict):
        raise ValueError("Expected an order object.")
    _hash(expected.get("hash"))
    if not _account(expected.get("destination")):
        raise ValueError("Destination must be a valid public Stellar G address.")
    _stroops(expected.get("amount"))
    memo = expected.get("memo")
    if not isinstance(memo, str) or not 1 <= len(memo) <= 28 or len(memo.encode("utf-8")) > 28:
        raise ValueError("Order memo must be 1–28 UTF-8 bytes.")


def verify(tx, ops, expected):
    """Check already-fetched Horizon JSON against the original merchant order."""
    try:
        validate_expected(expected)
    except ValueError as exc:
        return {"ok": False, "reasons": [str(exc)]}
    if not isinstance(tx, dict) or not isinstance(ops, list):
        return {"ok": False, "reasons": ["Invalid transaction or operations response."]}
    reasons = []
    tx_hash = expected["hash"].lower()
    if tx.get("hash") != tx_hash or tx.get("id", tx_hash) != tx_hash:
        reasons.append("Transaction hash does not match.")
    if tx.get("successful") is not True:
        reasons.append("Transaction did not succeed.")
    memo = expected["memo"]
    # Horizon may replace invalid UTF-8 in the display string. Check the original
    # bytes as well when available, and reject ambiguous replacements otherwise.
    encoded = base64.b64encode(memo.encode("utf-8")).decode("ascii")
    if (tx.get("memo_type") != "text" or tx.get("memo") != memo
            or tx.get("memo_bytes", encoded) != encoded
            or ("\ufffd" in memo and "memo_bytes" not in tx)):
        reasons.append("Exact text memo does not match.")
    count = tx.get("operation_count")
    if type(count) is not int or count != 1 or len(ops) != 1 or not isinstance(ops[0], dict):
        reasons.append("Expected exactly one operation in the transaction and receipt.")
        return {"ok": False, "reasons": reasons}

    op = ops[0]
    if op.get("transaction_hash") != tx_hash or op.get("transaction_successful") is not True:
        reasons.append("Operation is not tied to this successful transaction.")
    if op.get("type") != "payment" or type(op.get("type_i")) is not int or op["type_i"] != 1:
        reasons.append("Expected a direct payment operation.")
    if op.get("asset_type") != "native" or "asset_issuer" in op or "asset_code" in op:
        reasons.append("Expected native XLM.")
    if op.get("to") != expected["destination"] or "to_muxed" in op or "to_muxed_id" in op:
        reasons.append("Destination does not match the expected unmuxed account.")
    sender = op.get("from")
    if not _account(sender) or op.get("source_account", sender) != sender:
        reasons.append("Payment sender is missing or inconsistent.")
    elif sender == op.get("to"):
        reasons.append("Self-payments cannot settle an order.")
    try:
        if _stroops(op.get("amount")) != _stroops(expected["amount"]):
            reasons.append("Payment amount does not match.")
    except ValueError:
        reasons.append("Invalid payment amount.")
    return {"ok": not reasons, "reasons": reasons}


def _object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field.")
    return result


def _get(path):
    # HTTPSConnection does not follow redirects or resolve user-provided URLs.
    conn = http.client.HTTPSConnection(HOST, timeout=10)
    try:
        conn.request("GET", path, headers={"Accept": "application/json"})
        reply = conn.getresponse()
        if reply.status != 200:
            raise RuntimeError(f"Testnet Horizon lookup failed (HTTP {reply.status}).")
        data = reply.read(MAX_BODY + 1)
        if len(data) > MAX_BODY:
            raise RuntimeError("Testnet Horizon response exceeds the size limit.")
        obj = json.loads(data.decode("utf-8"), object_pairs_hook=_object)
        if not isinstance(obj, dict):
            raise RuntimeError("Expected a testnet Horizon JSON object.")
        return obj
    except (OSError, http.client.HTTPException, ValueError, RecursionError) as exc:
        raise RuntimeError("Cannot read a valid response from testnet Horizon.") from exc
    finally:
        conn.close()


def fetch_receipt(tx_hash):
    """GET a public testnet transaction and enough operations to detect multiples."""
    path = "/transactions/" + _hash(tx_hash)
    tx = _get(path)
    page = _get(path + "/operations?limit=2")
    embedded = page.get("_embedded")
    if not isinstance(embedded, dict) or not isinstance(embedded.get("records"), list):
        raise RuntimeError("Invalid Horizon operations page.")
    return tx, embedded["records"]


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    for name in ("hash", "destination", "amount", "memo"):
        parser.add_argument("--" + name, required=True)
    order = vars(parser.parse_args(argv))
    try:
        validate_expected(order)
        tx, ops = fetch_receipt(order["hash"])
    except (ValueError, RuntimeError) as exc:
        print(json.dumps({"ok": False, "reasons": [str(exc)]}))
        return 2
    result = verify(tx, ops, order)
    print(json.dumps(result))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
