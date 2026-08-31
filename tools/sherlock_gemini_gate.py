"""Live SHERLOCK Gemini compliance gate.

Verifies the deployed Cloud Run backend performs one real Gemini API call via
the grounded case-brief endpoint, using already-validated report and manifest
facts. This gate never reads, prints, or transmits any API key value; the key
lives only in Cloud Run secret wiring.

Usage:

    python tools/sherlock_gemini_gate.py --base-url https://sherlock-fire.web.app
"""

from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import uuid
import zipfile
from dataclasses import dataclass
from typing import Any
from urllib import error, parse, request

DEFAULT_BASE_URL = "https://sherlock-fire.web.app"


class GeminiGateError(RuntimeError):
    """Raised when the live Gemini compliance gate fails."""


@dataclass(frozen=True)
class HttpResult:
    status: int
    headers: dict[str, str]
    body: bytes

    def json(self) -> dict[str, Any]:
        try:
            value = json.loads(self.body.decode("utf-8"))
        except Exception as exc:  # noqa: BLE001 - diagnostic surface.
            raise GeminiGateError(
                f"response was not JSON: {exc}; body={self.body[:500]!r}"
            ) from None
        if not isinstance(value, dict):
            raise GeminiGateError(f"response JSON was not an object: {value!r}")
        return value

    def text(self) -> str:
        return self.body.decode("utf-8", errors="replace")


def log(message: str) -> None:
    print(message, flush=True)


def fail(message: str) -> None:
    raise GeminiGateError(message)


def base_url(value: str) -> str:
    normalized = (value or "").strip().rstrip("/")
    if not normalized:
        fail("base URL is required")
    parsed = parse.urlparse(normalized)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        fail(f"invalid base URL: {value!r}")
    return normalized


def request_http(
    method: str,
    base: str,
    path: str,
    *,
    json_body: dict[str, Any] | None = None,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    timeout: int = 120,
) -> HttpResult:
    url = f"{base}{path}"
    outgoing_headers = dict(headers or {})
    payload = data
    if json_body is not None:
        payload = json.dumps(json_body).encode("utf-8")
        outgoing_headers.setdefault("Content-Type", "application/json")
    req = request.Request(
        url, data=payload, headers=outgoing_headers, method=method.upper()
    )
    try:
        with request.urlopen(req, timeout=timeout) as response:  # noqa: S310
            return HttpResult(
                status=int(response.status),
                headers={key.lower(): value for key, value in response.headers.items()},
                body=response.read(),
            )
    except error.HTTPError as exc:
        return HttpResult(
            status=int(exc.code),
            headers={key.lower(): value for key, value in exc.headers.items()},
            body=exc.read(),
        )
    except error.URLError as exc:
        fail(f"{method} {path} failed: {exc}")


def require_status(result: HttpResult, expected: int, label: str) -> dict[str, Any]:
    if result.status != expected:
        detail = result.text()
        fail(
            f"{label} returned HTTP {result.status}, expected {expected}. "
            f"Body: {detail[:1000]}"
        )
    return result.json()


def multipart_body(
    field_name: str,
    filename: str,
    content: bytes,
    content_type: str,
) -> tuple[bytes, str]:
    boundary = f"----sherlock-gemini-gate-{uuid.uuid4().hex}"
    chunks = [
        f"--{boundary}\r\n".encode("utf-8"),
        (
            f'Content-Disposition: form-data; name="{field_name}"; '
            f'filename="{filename}"\r\n'
        ).encode("utf-8"),
        f"Content-Type: {content_type}\r\n\r\n".encode("utf-8"),
        content,
        b"\r\n",
        f"--{boundary}--\r\n".encode("utf-8"),
    ]
    return b"".join(chunks), f"multipart/form-data; boundary={boundary}"


def build_gate_zip(run_id: str) -> bytes:
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr(
            "evidence/gemini-gate-note.txt",
            "\n".join(
                [
                    "SHERLOCK GEMINI GATE EVIDENCE",
                    f"run_id: {run_id}",
                    "decision_date: 2026-08-31",
                    "This archive exists so the case-brief endpoint has validated report facts to summarize.",
                    "",
                ]
            ),
        )
    return buffer.getvalue()


def readiness_gate(base: str) -> None:
    payload = require_status(
        request_http("GET", base, "/api/readiness", timeout=30), 200, "readiness"
    )
    if payload.get("ok") is not True:
        fail(f"readiness was not ok: {json.dumps(payload, indent=2)[:2000]}")
    gemini = (payload.get("checks") or {}).get("gemini") or {}
    configured = gemini.get("configured")
    log(
        "PASS readiness gemini_configured="
        f"{str(configured).lower()} model={gemini.get('model')}"
    )
    if configured is not True:
        fail(
            "GEMINI_NOT_CONFIGURED: deployed readiness reports gemini config is "
            "missing. Do not claim compliance."
        )


def create_case(base: str, run_id: str) -> str:
    payload = require_status(
        request_http(
            "POST", base, "/api/cases", json_body={"name": f"GEMINI-GATE {run_id}"}
        ),
        200,
        "create case",
    )
    case_id = str(payload.get("case_id") or "")
    if not case_id.startswith("investigation_"):
        fail(f"create case returned invalid case_id: {payload!r}")
    log(f"PASS create case {case_id}")
    return case_id


def upload_zip(base: str, case_id: str, run_id: str) -> None:
    zip_bytes = build_gate_zip(run_id)
    body, content_type = multipart_body(
        "files", f"sherlock-gemini-gate-{run_id}.zip", zip_bytes, "application/zip"
    )
    payload = require_status(
        request_http(
            "POST",
            base,
            f"/api/cases/{parse.quote(case_id)}/evidence",
            data=body,
            headers={"Content-Type": content_type},
            timeout=120,
        ),
        200,
        "upload",
    )
    count = (payload.get("manifest") or {}).get("evidence_count")
    if count is None:
        count = payload.get("evidence_count")
    if not isinstance(count, int) or count < 1:
        fail(f"upload did not register evidence: {payload!r}")
    log(f"PASS upload evidence_count={count}")


def verify_report(base: str, case_id: str) -> None:
    payload = require_status(
        request_http(
            "POST", base, f"/api/cases/{parse.quote(case_id)}/report", timeout=120
        ),
        200,
        "report",
    )
    content = str(payload.get("content") or "")
    if "# Case Report" not in content:
        fail(f"report did not contain case report header: {payload!r}")
    log("PASS report")


def verify_gemini_brief(base: str, case_id: str) -> None:
    result = request_http(
        "POST",
        base,
        f"/api/cases/{parse.quote(case_id)}/gemini-brief",
        json_body={},
        timeout=120,
    )
    if result.status != 200:
        fail(
            f"gemini-brief returned HTTP {result.status}. Body: {result.text()[:1000]}"
        )
    payload = result.json()
    error = payload.get("error")
    if error == "GEMINI_NOT_CONFIGURED":
        fail(
            "GEMINI_NOT_CONFIGURED: the deployed endpoint has no Gemini API key. "
            "Do not claim compliance."
        )
    if payload.get("ok") is not True:
        fail(f"gemini-brief returned ok != true: {json.dumps(payload)[:2000]}")
    if payload.get("provider") != "gemini":
        fail(f"gemini-brief provider mismatch: {payload.get('provider')!r}")
    model = payload.get("model")
    if not isinstance(model, str) or not model.strip():
        fail(f"gemini-brief returned no model: {payload!r}")
    brief = str(payload.get("brief") or "").strip()
    if not brief:
        fail(f"gemini-brief returned an empty brief: {json.dumps(payload)[:2000]}")
    log(f"PASS gemini brief provider={payload.get('provider')} model={model}")
    log(f"PASS gemini brief chars={len(brief)}")


def run(base: str) -> None:
    run_id = time.strftime("%Y%m%dT%H%M%SZ", time.gmtime())
    log(f"SHERLOCK gemini gate: {base}")
    readiness_gate(base)
    case_id = create_case(base, run_id)
    upload_zip(base, case_id, run_id)
    verify_report(base, case_id)
    verify_gemini_brief(base, case_id)
    log(f"GEMINI GATE PASS case_id={case_id}")


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Run the live SHERLOCK Gemini compliance gate."
    )
    parser.add_argument(
        "--base-url",
        default=os.environ.get("SHERLOCK_BASE_URL", DEFAULT_BASE_URL),
        help=(
            "Deployed SHERLOCK base URL. Defaults to SHERLOCK_BASE_URL or "
            f"{DEFAULT_BASE_URL}."
        ),
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv or sys.argv[1:])
    try:
        run(base_url(args.base_url))
    except GeminiGateError as exc:
        print(f"GEMINI GATE FAIL: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
