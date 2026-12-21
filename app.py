"""Local Stellar Testnet checkout lab. Run python app.py and open the printed URL."""
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from receipt import fetch_receipt, validate_expected, verify

ROOT = Path(__file__).resolve().parent
WEB = {"": "index.html", "app.js": "app.js", "style.css": "style.css"}
MIME = {".html": "text/html", ".js": "text/javascript", ".css": "text/css"}


class Orders:
    """Atomic in-process claim guard. A process restart resets this demonstration."""
    def __init__(self):
        self.lock = threading.Lock()
        self.used = set()
        self.settled = set()

    def check(self, order, claim=False, lookup=fetch_receipt):
        validate_expected(order)
        txid = order["hash"].lower()
        tx, ops = lookup(txid)
        result = verify(tx, ops, order)
        key = order["destination"], order["memo"]
        with self.lock:
            duplicate = txid in self.used or key in self.settled
            if duplicate:
                result["ok"] = False
                result["reasons"].append("Receipt or order already recorded in this session.")
            recorded = claim and result["ok"]
            if recorded:
                self.used.add(txid)
                self.settled.add(key)
        op = ops[0] if len(ops) == 1 and isinstance(ops[0], dict) else {}
        actual = {"amount": op.get("amount"), "memo": tx.get("memo"),
                  "destination": op.get("to"), "asset": op.get("asset_type"),
                  "ledger": tx.get("ledger"), "time": tx.get("created_at")}
        return {**result, "recorded": recorded, "actual": actual}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass  # Keep order data out of local logs.

    def reply(self, data, code=200, kind="application/json"):
        if not isinstance(data, bytes):
            data = json.dumps(data, ensure_ascii=True, allow_nan=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; object-src 'none'; frame-ancestors 'none'; "
                         "base-uri 'none'; form-action 'none'")
        self.end_headers()
        self.wfile.write(data)

    def allowed(self):
        host = "127.0.0.1:" + str(self.server.server_port)
        origin = self.headers.get("Origin")
        return self.headers.get("Host") == host and origin in (None, "http://" + host)

    def do_GET(self):
        if not self.allowed():
            return self.reply({}, 403)
        if self.path == "/demo.json":
            path = ROOT / "demo.json"
            return self.reply(path.read_bytes() if path.is_file() else {"cases": []})
        if self.path.startswith("/") and self.path[1:] in WEB:
            path = ROOT / WEB[self.path[1:]]
            return self.reply(path.read_bytes(), kind=MIME[path.suffix])
        self.reply({}, 404)

    def do_POST(self):
        if not self.allowed() or self.headers.get("X-Orbit") != "checkout":
            return self.reply({}, 403)
        if self.path not in ("/check", "/record"):
            return self.reply({}, 404)
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if self.headers.get_content_type() != "application/json" or not 0 < size <= 2048:
                return self.reply({"error": "Expected a small JSON order."}, 400)
            order = json.loads(self.rfile.read(size).decode("utf-8"))
            if not isinstance(order, dict) or set(order) != {"hash", "destination", "amount", "memo"}:
                raise ValueError("Provide only hash, destination, amount and memo.")
            result = self.server.orders.check(order, claim=self.path == "/record")
        except (ValueError, RecursionError) as err:
            return self.reply({"error": str(err)}, 400)
        except RuntimeError as err:
            return self.reply({"error": str(err)}, 502)
        self.reply(result)


if __name__ == "__main__":
    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        server.orders = Orders()
        print(f"Open http://127.0.0.1:{server.server_port}/  (Ctrl+C to stop)", flush=True)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass

