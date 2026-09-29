"""Authoritative-frontend contract tests.

``public/`` is the single frontend implementation: the dev checkout root page
(``index.html``), the deployed Firebase Hosting site (``public/index.html``),
and the backend static mount all consume these same files. These tests pin the
contracts that matter across every consumer:

1. the dev root page references the authoritative assets (no second app.js);
2. no user-controlled value can reach an inline JavaScript handler;
3. the backend serves exactly the authoritative files in production layout;
4. case claims are gated on backend-confirmed evidence, not staged files;
5. both entry pages pin the same cache-bust versions for every asset.
"""

from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

from sherlock.api import create_app

REPO_ROOT = Path(__file__).resolve().parents[2]
ASSETS = REPO_ROOT / "public" / "assets"
INLINE_HANDLER_RE = re.compile(r"\son[a-z]+\s*=")


def test_dev_root_page_references_authoritative_assets() -> None:
    index = (REPO_ROOT / "index.html").read_text(encoding="utf-8")
    assert "/public/assets/app.js" in index
    assert "/public/assets/auth-hardening.js" in index
    # The removed competing implementation must not be referenced anywhere.
    assert "src/app.js" not in index
    assert "/src/styles.css" not in index


def test_single_application_implementation_exists() -> None:
    # One app.js only: the authoritative production bundle under public/.
    assert (ASSETS / "app.js").is_file()
    assert not (REPO_ROOT / "src" / "app.js").exists()
    assert not (REPO_ROOT / "src" / "sitecustomize.py").exists()
    # The absorbed second patch layer is gone; app.js is self-sufficient.
    assert not (ASSETS / "sherlock-hardening.js").exists()


def test_app_js_has_degraded_path_hardening() -> None:
    # After modularization, hardening lives in session.js; app.js imports it.
    session_js = (ASSETS / "session.js").read_text(encoding="utf-8")
    assert "AbortController" in session_js
    assert "circuitBreaker" in session_js
    assert "degradedEnvelope" in session_js
    assert "threshold: 3" in session_js or "threshold:3" in session_js
    assert "cooldownMs: 30000" in session_js or "cooldownMs:30000" in session_js


def test_no_inline_event_handlers_in_authoritative_frontend() -> None:
    """User-controlled values must never become executable handler source.

    Interpolating evidence-derived filenames into ``onclick="..."`` is the
    injection path removed by this contract; dynamic handlers must be bound
    with addEventListener and data attributes.
    """
    for asset in sorted(ASSETS.glob("*.js")):
        matches = INLINE_HANDLER_RE.search(asset.read_text(encoding="utf-8"))
        assert matches is None, f"{asset.name} embeds an inline event handler"


def test_clipboard_copy_uses_data_attribute_not_interpolation() -> None:
    app_js = (ASSETS / "app.js").read_text(encoding="utf-8")
    assert "onclick" not in app_js
    assert "dataset.copyValue" in app_js
    assert "navigator.clipboard.writeText(copy.dataset.copyValue" in app_js


def test_investigation_sequence_gated_on_registered_evidence() -> None:
    """Staged files are not evidence: no case fact may be asserted from them.

    Regression: after a failed upload, merely staged files made the workspace
    modal claim "Evidence registered in the case." The sequence must be gated
    on backend-confirmed registration (``caseRegistered``), and the staged
    state must offer a registration CTA instead of running the sequence.
    """
    investigation_js = (ASSETS / "investigation.js").read_text(encoding="utf-8")
    cases_js = (ASSETS / "cases.js").read_text(encoding="utf-8")

    # cases.js must own the registered-evidence gate, anchored on a live case
    # id AND a backend-confirmed evidence count.
    assert "export function caseRegistered()" in cases_js
    assert "state.activeCaseId && state.caseEvidenceCount > 0" in cases_js

    # The investigation sequence is gated on registration, not staging.
    assert "!caseRegistered()" in investigation_js
    # The modal branches for staged-but-unregistered files, naming the staged
    # files and offering sign-in / retry instead of asserting case facts.
    assert "FILES STAGED" in investigation_js
    assert "registerEvidenceBtn" in investigation_js
    assert "sherlock:register-evidence" in investigation_js


def test_entry_pages_pin_the_same_asset_versions() -> None:
    """Both entry pages pin identical cache-bust versions for every asset.

    Regression: a cache-bust that bumped only ``public/index.html`` left the
    served root page referencing bare URLs, so browsers could pin stale
    modules indefinitely. Every asset reference on both entry pages must
    carry a version, and the versions must agree.
    """
    asset_re = re.compile(
        r'(?:src|href)="\./(?:public/)?assets/([a-z0-9-]+\.(?:js|css))(?:\?v=([a-z0-9-]+))?"'
    )
    versions: dict[str, set[str]] = {}
    unversioned: list[str] = []
    for entry in ("index.html", "public/index.html"):
        text = (REPO_ROOT / entry).read_text(encoding="utf-8")
        for asset, version in asset_re.findall(text):
            if not version:
                unversioned.append(f"{entry}: {asset}")
            else:
                versions.setdefault(asset, set()).add(version)
    assert versions, "no asset references found on the entry pages"
    assert not unversioned, f"asset references without a cache-bust version: {unversioned}"
    for asset, found in versions.items():
        assert len(found) == 1, f"{asset} is pinned at different versions across entry pages: {sorted(found)}"


def test_backend_serves_authoritative_frontend_files() -> None:
    app = create_app(case_store=REPO_ROOT / ".sherlock-test-nonexistent")
    with TestClient(app) as client:
        root = client.get("/")
        assert root.status_code == 200
        assert "/public/assets/app.js" in root.text
        for name in ("app.js", "auth-hardening.js", "style.css", "report-tools.css"):
            served = client.get(f"/public/assets/{name}")
            assert served.status_code == 200, name
        # The dev page and the deployed page must reference the same bundle.
        deployed = (REPO_ROOT / "public" / "index.html").read_text(encoding="utf-8")
        assert 'src="./assets/app.js' in deployed
        assert "sherlock-hardening.js" not in deployed
