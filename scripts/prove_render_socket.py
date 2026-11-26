"""Real-socket proof: start the Render entry under uvicorn, then use HTTP.

Usage (from the repo root, ERIE installed):
  python scripts/prove_render_socket.py <frankenstein.txt> <k_record.json> [port]
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def call(url: str, body: dict | None = None, origin: str | None = None, method: str | None = None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    if data:
        req.add_header("Content-Type", "application/json")
    if origin:
        req.add_header("Origin", origin)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, dict(r.headers), json.loads(r.read() or b"null")
    except urllib.error.HTTPError as e:
        return e.code, dict(e.headers), None


def main() -> int:
    corpus, krec = sys.argv[1], sys.argv[2]
    port = sys.argv[3] if len(sys.argv) > 3 else "8123"
    env = dict(os.environ, SHERLOCK_CORPUS_PATH=corpus, SHERLOCK_K_RECORD_PATH=krec,
               SHERLOCK_SEARCH_CORS_ORIGINS="https://app.example",
               SHERLOCK_CASE_STORE=tempfile.mkdtemp(), PYTHONPATH="src")
    env.pop("NIM_API_KEY", None)  # proof runs without a rerank key
    p = subprocess.Popen([sys.executable, "-m", "uvicorn", "sherlock.render_app:app",
                          "--host", "127.0.0.1", "--port", port], env=env)
    b = f"http://127.0.0.1:{port}/api/search"
    try:
        for _ in range(60):
            try:
                print("health", call(b + "/health")[::2]); break
            except OSError:
                time.sleep(1)
        for _ in range(120):
            st = call(b + "/boot-status")[2]
            if st["state"] in ("ready", "failed", "skipped"):
                break
            time.sleep(1)
        print("boot-status", st)
        print("case", call(b + "/cases/frankenstein")[2])
        s, _, ans = call(b + "/cases/frankenstein/ask", {"question": "Who is Victor Frankenstein?"})
        print("ask", s, json.dumps(ans)[:600])
        s, h, _ = call(b + "/health", origin="https://app.example")
        print("cors allowed origin ->", h.get("access-control-allow-origin"))
        s, h, _ = call(b + "/health", origin="https://evil.example")
        print("cors other origin ->", h.get("access-control-allow-origin"))
        return 0 if st["state"] == "ready" and s == 200 else 1
    finally:
        p.terminate()


if __name__ == "__main__":
    raise SystemExit(main())
