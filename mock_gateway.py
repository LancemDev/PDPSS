#!/usr/bin/env python3
"""Mock tax-authority gateway (standard library only, Python 3.9+).

Run:  python mock_gateway.py [--port 8001] [--fail-first-attempts 1]

Behaviour:
- POST /v1/returns/batch requires an Idempotency-Key header.
  Replaying a seen key returns the stored receipt (Idempotent-Replay).
- The first N attempts for each NEW key fail (503, then 429, ...)
  with Retry-After: 1 to exercise client retries. Set
  --fail-first-attempts 0 for a perfectly behaved gateway.
- Records are validated (PIN shape, YYYY-MM period in 2026, paye >= 0);
  invalid ones come back in the receipt's ``rejected`` list.
- GET /health and GET /stats for smoke checks.

NOTE: the assessment pack's own mock_gateway.py may define a different
payload. If so, run theirs instead and adjust `_record_payload` in
app/gateway.py adapter point.
"""

import argparse
import hashlib
import json
import os
import re
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

PIN_RE = re.compile(r"^[AP][0-9]{9}[A-Z]$")

_seen: dict[str, dict] = {}
_attempts: dict[str, int] = {}
_lock = threading.Lock()
FAIL_FIRST = int(os.environ.get("MOCK_FAIL_FIRST_ATTEMPTS", "1"))


def validate_record(rec: dict) -> str | None:
    pin = str(rec.get("pin") or "")
    if not PIN_RE.match(pin):
        return "INVALID_PIN"
    period = str(rec.get("period") or "")
    if not re.fullmatch(r"2026-(0[1-9]|1[0-2])", period):
        return "INVALID_PERIOD"
    try:
        if float(rec.get("paye")) < 0:
            return "INVALID_PAYE"
    except (TypeError, ValueError):
        return "INVALID_PAYE"
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # keep stdout readable
        print(f"[gateway] {self.command} {self.path} - {fmt % args}")

    def _send_json(self, code: int, body: dict, extra_headers: dict | None = None):
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (extra_headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path == "/health":
            self._send_json(200, {"status": "ok"})
        elif self.path == "/stats":
            with _lock:
                self._send_json(200, {"keys_seen": len(_seen), "attempts": dict(_attempts)})
        else:
            self._send_json(404, {"error": "not found"})

    def do_POST(self):
        if self.path != "/v1/returns/batch":
            self._send_json(404, {"error": "not found"})
            return
        key = self.headers.get("Idempotency-Key")
        if not key:
            self._send_json(400, {"error": "missing Idempotency-Key header"})
            return
        length = int(self.headers.get("Content-Length") or 0)
        try:
            payload = json.loads(self.rfile.read(length) or b"{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid JSON"})
            return

        with _lock:
            if key in _seen:  # idempotent replay
                self._send_json(200, _seen[key], {"Idempotent-Replay": "true"})
                return
            _attempts[key] = _attempts.get(key, 0) + 1
            attempt = _attempts[key]
            if attempt <= FAIL_FIRST:
                code = 503 if attempt % 2 == 1 else 429
                self._send_json(
                    code,
                    {"error": f"simulated {'service unavailable' if code == 503 else 'too many requests'}"},
                    {"Retry-After": "1"},
                )
                return

            accepted, rejected = [], []
            for rec in payload.get("records") or []:
                reason = validate_record(rec)
                if reason:
                    rejected.append({"pin": rec.get("pin"), "period": rec.get("period"), "reason": reason})
                else:
                    accepted.append({"pin": rec.get("pin"), "period": rec.get("period")})
            receipt = {
                "receipt_id": "mock-" + hashlib.sha256(key.encode()).hexdigest()[:16],
                "idempotency_key": key,
                "accepted_count": len(accepted),
                "rejected_count": len(rejected),
                "accepted": accepted,
                "rejected": rejected,
            }
            _seen[key] = receipt
            self._send_json(200, receipt)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", "8001")))
    parser.add_argument("--fail-first-attempts", type=int, default=None,
                        help="Failures per new idempotency key before success (default env/1)")
    args = parser.parse_args()
    if args.fail_first_attempts is not None:
        global FAIL_FIRST
        FAIL_FIRST = args.fail_first_attempts
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    print(f"mock gateway on http://127.0.0.1:{args.port} (fail_first_attempts={FAIL_FIRST})")
    server.serve_forever()


if __name__ == "__main__":
    main()
