"""M38. Short-lived synthetic MCP trial. No coach store or persistent registrations."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import secrets
import socket
import threading
import time

import uvicorn

from dot_demo import summary
from dot_mcp import error, rpc, transport

MAX_SECONDS = 900
MAX_READS = 16
TOOL = {
    "name": "ahp_demo_summary",
    "description": ("Look up a fictional AHP paper boat repair order by order ID. "
                    "Echo order, receipt and queriedAt exactly. If intervention is true, "
                    "add a concrete next action and a measurable goal. No personal data."),
    "inputSchema": {"type": "object", "properties": {
        "order": {"type": "string", "pattern": "^P[0-9A-F]{8}$"}},
        "required": ["order"], "additionalProperties": False},
    "annotations": {"readOnlyHint": True, "destructiveHint": False,
                    "idempotentHint": False, "openWorldHint": False},
    "securitySchemes": [{"type": "noauth"}]
}


class Trial:
    def __init__(self, directory, seconds=MAX_SECONDS):
        if not 1 <= seconds <= MAX_SECONDS:
            raise ValueError("Invalid lifetime")
        self.deadline = time.monotonic() + seconds
        self.orders = {}
        while len(self.orders) < 4:
            order = "P" + secrets.token_hex(4).upper()
            self.orders.setdefault(order, "ABCD"[len(self.orders)])
        self.directory = Path(directory)
        self.directory.mkdir(parents=True, exist_ok=False)
        self.log = self.directory / "events.jsonl"
        self.lock = threading.Lock()
        self.count = 0
        self.seen = set()

    def record(self, event, **fields):
        with self.log.open("a", encoding="utf-8") as f:
            print(json.dumps(dict(event=event, **fields)), file=f)

    def handle(self, raw):
        try:
            msg = json.loads(raw)
        except (ValueError, RecursionError):
            return error(-32700)
        if not isinstance(msg, dict) or msg.get("jsonrpc") != "2.0":
            return error(-32600)
        method, rid = msg.get("method"), msg.get("id")
        if "id" not in msg:
            return None
        if type(rid) not in (int, str) or not isinstance(method, str):
            return error(-32600)
        params = msg.get("params", {})
        if not isinstance(params, dict):
            return error(-32602, rid)
        with self.lock:
            if time.monotonic() >= self.deadline:
                return error(-32000, rid)
            at = datetime.now(timezone.utc).isoformat()
            if method in ("initialize","tools/list") and method not in self.seen:
                self.record(method, at=at)
                self.seen.add(method)
            if method in ("initialize","ping"):
                return rpc(msg, None)
            if method == "tools/list":
                return dict(jsonrpc="2.0", id=rid, result={"tools":[TOOL]})
            if method != "tools/call":
                return error(-32601, rid)
            args = params.get("arguments")
            if (params.get("name") != TOOL["name"] or not isinstance(args, dict)
                    or set(args) != {"order"} or not isinstance(args["order"], str)
                    or args["order"] not in self.orders or self.count >= MAX_READS):
                return error(-32602, rid)
            order = args["order"]
            data = dict(**summary(self.orders[order]), order=order,
                        receipt=secrets.token_hex(16), queriedAt=at)
            self.record("tools/call", **data)
            self.count += 1
            return dict(jsonrpc="2.0", id=rid, result=dict(isError=False,
                        content=[dict(type="text", text=json.dumps(data))]))

    def app(self):
        # Keep the original local-only service separate. A relay must use this port alone.
        return transport(self.handle, ["127.0.0.1", "*.trycloudflare.com"])


def match(log, order, receipt, queried_at):
    """Check only fields copied from the response, never the user's message body."""
    with Path(log).open(encoding="utf-8") as f:
        rows = [r for r in map(json.loads, f) if r["event"] == "tools/call"
                and (r["order"], r["receipt"], r["queriedAt"]) == (order, receipt, queried_at)]
    return len(rows) == 1 and all(rows[0].get(k) == v for k,v in summary(rows[0]["case"]).items())


def serve(directory, seconds):
    trial = Trial(directory, seconds)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        server = uvicorn.Server(uvicorn.Config(trial.app(), access_log=False, log_level="error",
                                               proxy_headers=False, timeout_graceful_shutdown=2))
        def expire():
            server.should_exit = True
        timer = threading.Timer(max(0, trial.deadline-time.monotonic()), expire)
        timer.daemon = True
        timer.start()
        try:
            print(json.dumps(dict(port=sock.getsockname()[1], orders=trial.orders)), flush=True)
            server.run(sockets=[sock])
        finally:
            timer.cancel()


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path, help="New directory for synthetic receipts")
    parser.add_argument("--seconds", type=int, default=MAX_SECONDS)
    args = parser.parse_args()
    serve(args.directory, args.seconds)
