"""Generate three public Stellar Testnet receipt examples with fake XLM.

Run with python -I -B generate_demo.py in a venv with stellar-sdk==17.0.2.
The script accepts no inputs and refuses to replace an existing demo.json.
Both disposable keys are created in memory and never exported.
"""

import json
import sys
from decimal import Decimal
from pathlib import Path

import requests
from stellar_sdk import Account, Asset, Keypair, Network, TransactionBuilder


HORIZON = "https://horizon-testnet.stellar.org"
FAUCET = "https://friendbot.stellar.org/"
PASSPHRASE = "Test SDF Network ; September 2015"
PAYMENTS = (("1.25", "ORDER-42"), ("1.20", "ORDER-42"), ("1.25", "ORDER-43"))
OUTPUT = Path(__file__).resolve().with_name("demo.json")


class DemoError(Exception):
    """Only include fixed, non-sensitive status messages."""


def require(condition, message):
    if not condition:
        raise DemoError(message)


def api(path, *, fund=None, envelope=None):
    """Contact only the fixed Testnet hosts. Never use redirects or local auth."""
    require(HORIZON == "https://horizon-testnet.stellar.org"
            and FAUCET == "https://friendbot.stellar.org/"
            and PASSPHRASE == "Test SDF Network ; September 2015"
            and Network.TESTNET_NETWORK_PASSPHRASE == PASSPHRASE,
            "Testnet settings mismatch.")
    if fund is not None:
        require(path == "/" and envelope is None, "Unexpected funding request.")
        url = FAUCET + "?addr=" + fund
    else:
        url = HORIZON + path
    data = None
    if envelope is not None:
        require(path == "/transactions" and envelope.network_passphrase == PASSPHRASE,
                "Refusing to submit outside Testnet.")
        data = {"tx": envelope.to_xdr()}
    with requests.Session() as session:
        session.trust_env = False
        with session.request("GET" if data is None else "POST", url, data=data,
                             allow_redirects=False, timeout=(10, 60)) as response:
            require(response.url == url and response.status_code == 200,
                    f"Testnet request failed (HTTP {response.status_code}).")
            return response.json()


def check_network():
    require(api("/").get("network_passphrase") == PASSPHRASE,
            "Horizon did not identify itself as Stellar Testnet.")


def generate():
    require(len(sys.argv) == 1, "No arguments accepted.")
    require(not OUTPUT.exists() and not OUTPUT.is_symlink(), "demo.json already exists.")
    check_network()
    payer = Keypair.random()
    source = payer.public_key
    destination = Keypair.random().public_key
    require(source != destination, "Accounts must differ.")
    api("/", fund=source)
    account_info = api("/accounts/" + source)
    require(account_info["account_id"] == source, "Unexpected funded account.")
    account = Account(source, int(account_info["sequence"]))

    def submit(amount, memo=None):
        check_network()
        builder = TransactionBuilder(account, network_passphrase=PASSPHRASE, base_fee=100)
        if memo is None:
            builder.append_create_account_op(destination, amount)
        else:
            builder.append_payment_op(destination, Asset.native(), amount)
            builder.add_text_memo(memo)
        envelope = builder.set_timeout(120).build()
        require(envelope.network_passphrase == PASSPHRASE, "Wrong signing network.")
        envelope.sign(payer)
        tx_hash = envelope.hash_hex()
        result = api("/transactions", envelope=envelope)
        require(result["successful"] is True and result["hash"] == tx_hash,
                "Transaction was not confirmed by Testnet.")
        return tx_hash

    submit("2.00")  # Create the disposable merchant with fake XLM.
    cases = []
    for amount, memo in PAYMENTS:
        tx_hash = submit(amount, memo)
        path = "/transactions/" + tx_hash
        tx = api(path)
        ops = api(path + "/operations")["_embedded"]["records"]
        require(tx["successful"] is True and tx["hash"] == tx_hash
                and tx["source_account"] == source and tx["memo_type"] == "text"
                and tx["memo"] == memo and tx["operation_count"] == len(ops) == 1,
                "Published Testnet transaction did not match the request.")
        op = ops[0]
        require(op["transaction_hash"] == tx_hash and op["transaction_successful"] is True
                and op["type"] == "payment" and op["asset_type"] == "native"
                and op["from"] == source and op["to"] == destination
                and Decimal(op["amount"]) == Decimal(amount),
                "Published Testnet payment did not match the request.")
        cases.append({"hash": tx_hash, "amount": amount, "memo": memo})
        print("Verified Testnet payment", tx_hash, flush=True)
    with OUTPUT.open("x", encoding="utf-8", newline="\n") as output:
        json.dump({"destination": destination, "cases": cases}, output, indent=2)
        output.write("\n")


if __name__ == "__main__":
    try:
        generate()
    except DemoError as error:
        sys.exit(str(error))
    except Exception as error:
        sys.exit(f"Stopped ({type(error).__name__}). No recovery credentials were saved.")
