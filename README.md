# OrbitReceipt

**A receipt can be genuine and still belong to the wrong order.** OrbitReceipt is a local checkout simulator for teams testing Stellar payment integrations. Check an order against a public Testnet transaction, see why it matches or fails, and block a second claim within the same session.

Created for [Stellar Hacks · Full Orbit](https://dorahacks.io/hackathon/stellar-hacks-full-orbit/detail). This is an educational Testnet prototype. It has no access to a real wallet, handles no private keys in the verifier and does not transfer money.

## Try it

From the repository folder run one command with Python 3.11 or newer. No package installation is needed for the app.

```console
python app.py
```

Open the printed **http://127.0.0.1** address. The app binds to an available loopback port. Keep the terminal open. Internet access to testnet Horizon is required. Stop the server with Ctrl+C.

1. Choose **Short by 0.05 XLM** and press **Check testnet receipt**. It should fail the amount check.
2. Choose **Different memo** and check again. The destination and amount match but the payment is for ORDER-43.
3. Choose **Exact payment**, check it, then select **Mark as used in this session**. Check it once more to see the duplicate claim blocked.
4. Restart the server to reset the lab. Only the order details in the form are trusted. In a real checkout they would come from the merchant's database.

## On-chain evidence

All three public test transactions were generated for this project on 21 December 2026 UTC. The expected order is **ORDER-42** for **1.25 native XLM** to the same disposable Testnet recipient in [demo.json](demo.json). Each link opens the transaction in Stellar's public testnet Horizon API.

| Receipt | On-chain payment | Decision before recording |
|---|---|---|
| [Ledger 6360985](https://horizon-testnet.stellar.org/transactions/6a10de6c1fe28d2ac1eefb4e1b6b0f16635cef42100bd999b4cc1dd67f6192a1) | 1.25 XLM · ORDER-42 | Match |
| [Ledger 6360986](https://horizon-testnet.stellar.org/transactions/800b6f4223a342002bca1cab47b804edd454385d68a5133da3c21a575d996733) | 1.20 XLM · ORDER-42 | Hold for amount mismatch |
| [Ledger 6360987](https://horizon-testnet.stellar.org/transactions/119a694d5aeba873cf66ec4c5d4f95fc4bb2a5d9c59a3ea72535b18608b90408) | 1.25 XLM · ORDER-43 | Hold for memo mismatch |

These are real Testnet records funded by the free [Friendbot faucet](https://developers.stellar.org/docs/networks). Test assets have no monetary value. No funds were sent to end users. Retention limits or a Testnet reset can remove these records. If that happens, the UI reports a failed lookup. It never substitutes mock evidence.

## How verification works

The application reads the transaction and its [operations](https://developers.stellar.org/docs/data/apis/horizon/api-reference/retrieve-a-transactions-operations) over HTTPS from a fixed testnet host. It verifies the requested hash, success status and a single direct native payment. The recipient must match exactly and differ from the sender. The memo must be text and match the expected UTF-8 bytes when available. Amounts use integer stroops, so one stroop makes a difference. Issued assets, routes, batches and muxed recipients are deliberately out of scope.

A read-only check leaves the order available. Recording repeats the lookup, then takes one lock to check and mark both the transaction hash and the order's destination and memo. No on-chain write occurs. The local server does not log order data. The verifier sends only the transaction hash to Horizon.

### Command line and tests

```console
python receipt.py --hash 6a10de6c1fe28d2ac1eefb4e1b6b0f16635cef42100bd999b4cc1dd67f6192a1 --destination GAJLQRH4OYKEZ6QIDH6UQEXJK42I3S5N3GRF3TSBTSU2HOZOHCFTQOQX --amount 1.25 --memo ORDER-42
python -B -m unittest -v
```

The standalone CLI returns JSON. Exit codes are 0 for match, 1 for mismatch and 2 for bad input or network failure. The CLI has no claim memory. The 15 offline tests include malformed inputs, mismatched operations, failed lookups and 40 concurrent attempts to record one receipt. The three Testnet examples and a duplicate claim were separately exercised through the browser interface.

### Optional regeneration

Only if the public records are lost, make a fresh working directory, copy **generate_demo.py** alone into it and use a temporary Python environment with `stellar-sdk==17.0.2`. Run `python -I -B generate_demo.py`. This optional script creates new disposable keys in memory, uses Friendbot and submits four Testnet transactions, one account creation followed by three payments. It writes only public examples and refuses to overwrite demo.json. Review the new hashes before using that file in the app. Regeneration cannot restore original ledger numbers.

### Limitations and disclosure

This app trusts Horizon and assumes one merchant operator. Claim state is in memory and resets on shutdown. Production use would require authenticated access, durable transactional storage, unique order references, independent order records, reconciliation of refunds and handling of expired orders. The project does not cover final fulfillment.

The source, tests, demonstration transactions and documentation were created during the Full Orbit submission window using OpenAI Codex. Test data is synthetic, with payments actually executed on Stellar Testnet. The [MIT license](LICENSE) applies to this repository's code.
