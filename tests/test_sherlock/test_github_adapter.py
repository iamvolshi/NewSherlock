"""GitHub adapter: parsing, fetch (stub transport, no network), caps, ingest, scope."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock import github_adapter as ga
from sherlock.api import create_app

G = "/api/github"
TOK_A = "a" * 40
TOK_B = "b" * 40
README = "# Lanternfish\n\nLanternfish is a tiny tool that counts glowing fish in the harbor.\n"
CODE = "def count_fish(net):\n    \"\"\"Return the number of glowing fish caught in the net.\"\"\"\n    return len(net)\n"
SECRET = "def vault_door():\n    return 'zebra-quartz-passphrase hidden in the vault'\n"


def make_transport(files: dict[str, bytes], *, private: bool = False, calls: list[str] | None = None, status: int = 200,
                   headers: dict[str, str] | None = None) -> ga.Transport:
    def t(url: str, h: dict[str, str], max_bytes: int) -> tuple[int, dict[str, str], bytes]:
        if calls is not None:
            calls.append(url)
        if status != 200:
            return status, headers or {}, b"{}"
        if url.endswith("/repos/o/r") or url.endswith("/repos/x/y"):
            return 200, {}, json.dumps({"default_branch": "main", "private": private}).encode()
        if "/git/trees/" in url:
            tree = [{"path": p, "type": "blob", "size": len(b)} for p, b in files.items()]
            return 200, {}, json.dumps({"tree": tree, "truncated": False}).encode()
        path = url.split("/main/", 1)[1]
        return (200, {}, files[path][: max_bytes + 1]) if path in files else (404, {}, b"")
    return t


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("SHERLOCK_SEARCH_API_KEY", raising=False)
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        yield c


def attach(c: TestClient, files: dict[str, bytes], tok: str = TOK_A, repo: str = "o/r", **kw: Any) -> dict[str, Any]:
    c.app.state.github_transport = make_transport(files, **kw)
    r = c.post(f"{G}/attach", json={"repo": repo}, headers={"X-Sherlock-Session": tok})
    assert r.status_code == 202, r.text
    for _ in range(200):
        st = c.get(f"{G}/status", headers={"X-Sherlock-Session": tok}).json()
        if st["state"] in ("ready", "failed"):
            return st
        time.sleep(0.05)
    raise AssertionError("ingest did not finish")


# ---- parse / validation ----

@pytest.mark.parametrize("raw,slug,branch,folder", [
    ("o/r", "o/r", None, ""),
    ("https://github.com/o/r", "o/r", None, ""),
    ("github.com/o/r.git", "o/r", None, ""),
    ("https://github.com/o/r/tree/dev/src/lib", "o/r", "dev", "src/lib"),
])
def test_parse_ok(raw: str, slug: str, branch: str | None, folder: str) -> None:
    t = ga.parse_target(raw)
    assert (t.slug, t.branch, t.folder) == (slug, branch, folder)


@pytest.mark.parametrize("raw", [
    "http://github.com/o/r", "https://evil.com/o/r", "https://github.com.evil.com/o/r",
    "https://github.com@evil.com/o/r", "https://user:pw@github.com/o/r", "https://github.com:444/o/r",
    "file:///etc/passwd", "o", "o/r/x", "../r", "o/..", "o/r name", "https://github.com/o",
    "https://github.com/o/r/blob/main/x", "",
])
def test_parse_rejects(raw: str) -> None:
    with pytest.raises(ga.GhError) as e:
        ga.parse_target(raw)
    assert e.value.code == "invalid_repo"


@pytest.mark.parametrize("branch,folder", [("a..b", None), ("-x", None), ("a b", None), (None, "../etc"), (None, "a\\b")])
def test_parse_rejects_branch_folder(branch: str | None, folder: str | None) -> None:
    with pytest.raises(ga.GhError):
        ga.parse_target("o/r", branch, folder)


def test_attach_bad_repo_and_session(client: TestClient) -> None:
    assert client.post(f"{G}/attach", json={"repo": "https://evil.com/o/r"}, headers={"X-Sherlock-Session": TOK_A}).status_code == 400
    assert client.post(f"{G}/attach", json={"repo": "o/r"}).status_code == 401
    assert client.get(f"{G}/status", headers={"X-Sherlock-Session": "short"}).status_code == 401


def test_session_mint_is_valid(client: TestClient) -> None:
    tok = client.post(f"{G}/session").json()["session"]
    assert ga._SESSION.match(tok)


# ---- fetch ----

def test_fetch_host_guard() -> None:
    with pytest.raises(ga.GhError):
        ga._get(make_transport({}), "https://evil.com/x", 10)
    with pytest.raises(ga.GhError):
        ga._get(make_transport({}), "http://api.github.com/x", 10)


def test_rate_limit_error(client: TestClient) -> None:
    st = attach(client, {}, status=403, headers={"x-ratelimit-remaining": "0", "x-ratelimit-reset": "1790000000"})
    assert st["state"] == "failed"
    assert st["error"] == {"code": "github_rate_limited", "message": st["error"]["message"], "reset_at": 1790000000}


def test_private_repo_refused(client: TestClient) -> None:
    st = attach(client, {"README.md": README.encode()}, private=True)
    assert st["error"]["code"] == "repo_not_found"


def test_token_header_only_when_set(monkeypatch: pytest.MonkeyPatch) -> None:
    seen: list[dict[str, str]] = []

    def t(url: str, h: dict[str, str], n: int) -> tuple[int, dict[str, str], bytes]:
        seen.append(h)
        return 200, {}, b"{}"
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    ga._get(t, "https://api.github.com/x", 10)
    monkeypatch.setenv("GITHUB_TOKEN", "tok123")
    ga._get(t, "https://api.github.com/x", 10)
    assert "Authorization" not in seen[0] and seen[1]["Authorization"] == "Bearer tok123"


# ---- skip rules and caps ----

def test_binary_skipped(client: TestClient) -> None:
    files = {"README.md": README.encode(), "logo.png": b"\x89PNG\x00\x01", "data.txt": b"\x00\x01\x02binary",
             "latin.txt": b"caf\xe9 \xff", "node_modules/x/index.js": b"x=1", "package-lock.json": b"{}"}
    st = attach(client, files)
    assert st["state"] == "ready" and st["files_ingested"] == 1
    assert st["skipped"] == {"binary": 3, "ignored_dir": 2}
    assert st["files_skipped"] == 5


def test_caps(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    monkeypatch.setitem(ga.CAPS, "max_files", 2)
    monkeypatch.setitem(ga.CAPS, "max_file_bytes", 500)
    files = {"README.md": README.encode(), "a.py": CODE.encode(), "b.py": CODE.encode() + b"#", "big.py": b"x = 1\n" * 200}
    st = attach(client, files)
    assert st["files_ingested"] == 2 and st["truncated"] is True
    assert st["skipped"] == {"too_large": 1, "over_file_cap": 1}


def test_total_cap(monkeypatch: pytest.MonkeyPatch, client: TestClient) -> None:
    monkeypatch.setitem(ga.CAPS, "max_total_bytes", len(README) + 10)
    st = attach(client, {"README.md": README.encode(), "a.py": CODE.encode()})
    assert st["files_ingested"] == 1 and st["skipped"] == {"over_total_cap": 1}


def test_status_names_every_file_with_fate(client: TestClient) -> None:
    files = {
        "README.md": README.encode(),
        "src/fish.py": CODE.encode(),
        "logo.png": b"\x89PNG\x00\x01",
        "memo.docx": b"PK\x03\x04\x00\x00binary-zip",
        "empty.txt": b"",
        "node_modules/x/index.js": b"x=1",
    }
    st = attach(client, files)
    assert st["state"] == "ready"
    by_path = {f["path"]: f for f in st["files"]}
    assert sorted(by_path) == sorted(files)
    assert [f["path"] for f in st["files"]] == sorted(files)  # sorted by path
    assert by_path["README.md"]["fate"] == "read" and by_path["README.md"]["passages"] >= 1
    assert by_path["src/fish.py"]["fate"] == "read" and by_path["src/fish.py"]["passages"] >= 1
    assert by_path["logo.png"] == {"path": "logo.png", "fate": "skipped", "reason": "binary"}
    assert by_path["memo.docx"] == {"path": "memo.docx", "fate": "skipped", "reason": "binary"}
    assert by_path["empty.txt"] == {"path": "empty.txt", "fate": "skipped", "reason": "empty"}
    assert by_path["node_modules/x/index.js"] == {
        "path": "node_modules/x/index.js", "fate": "skipped", "reason": "ignored_dir"}
    read = [f for f in st["files"] if f["fate"] == "read"]
    assert len(read) == st["files_ingested"] == 2
    assert len(st["files"]) - len(read) == st["files_skipped"] == 4
    assert sum(f["passages"] for f in read) == st["passages"]


def test_folder_filter(client: TestClient) -> None:
    client.app.state.github_transport = make_transport({"README.md": README.encode(), "src/a.py": CODE.encode()})
    client.post(f"{G}/attach", json={"repo": "o/r", "folder": "src"}, headers={"X-Sherlock-Session": TOK_A})
    for _ in range(100):
        st = client.get(f"{G}/status", headers={"X-Sherlock-Session": TOK_A}).json()
        if st["state"] in ("ready", "failed"):
            break
        time.sleep(0.05)
    assert st["files_listed"] == 1 and st["folder"] == "src"


# ---- ingest, provenance, answer ----

def test_answer_has_path_and_kid(client: TestClient) -> None:
    st = attach(client, {"README.md": README.encode(), "src/fish.py": CODE.encode(), "vault.py": SECRET.encode()})
    assert st["state"] == "ready" and st["passages"] >= 3 and st["files_ingested"] == 3
    r = client.post(f"{G}/ask", json={"question": "How are glowing fish counted in the net?"}, headers={"X-Sherlock-Session": TOK_A})
    assert r.status_code == 200, r.text
    a = r.json()
    assert a["state"] == "found" and a["status"] in ("SUPPORTED", "WEAK_SUPPORT")
    top = a["provenance"][0]
    assert top["path"] == "src/fish.py" and top["repo"] == "o/r" and top["branch"] == "main"
    assert top["kid"] >= 1 and top["source"] == "o/r@main:src/fish.py" and top["evidence_id"]
    assert "[KID" in a["text"]
    # one ERIE evidence per file
    assert len({p["evidence_id"] for p in a["provenance"]}) == len({p["path"] for p in a["provenance"]})


def test_ask_before_ready_and_unattached(client: TestClient) -> None:
    h = {"X-Sherlock-Session": TOK_A}
    assert client.post(f"{G}/ask", json={"question": "q"}, headers=h).status_code == 404
    assert client.get(f"{G}/status", headers=h).status_code == 404


# ---- per-user scope ----

def test_isolation_between_users(client: TestClient) -> None:
    attach(client, {"README.md": README.encode(), "vault.py": SECRET.encode()}, tok=TOK_A)
    attach(client, {"README.md": README.encode(), "src/fish.py": CODE.encode()}, tok=TOK_B)
    q = {"question": "zebra quartz passphrase vault"}
    a = client.post(f"{G}/ask", json=q, headers={"X-Sherlock-Session": TOK_A}).json()
    b = client.post(f"{G}/ask", json=q, headers={"X-Sherlock-Session": TOK_B}).json()
    assert any("zebra-quartz" in p["excerpt"] for p in a["provenance"])
    assert not any("zebra" in p["excerpt"] for p in b["provenance"]) and "zebra-quartz" not in b["text"]
    assert all(p["path"] != "vault.py" for p in b["provenance"])


def test_gh_cases_hidden_from_search_routes(client: TestClient) -> None:
    attach(client, {"README.md": README.encode()})
    assert client.get("/api/search/cases").json() == {"cases": []}
    case = "gh-" + __import__("hashlib").sha256(TOK_A.encode()).hexdigest()[:32]
    assert client.get(f"/api/search/cases/{case}").status_code == 404
    assert client.post(f"/api/search/cases/{case}/ask", json={"question": "fish"}).status_code == 404


def test_no_frankenstein_mixed_in(client: TestClient) -> None:
    client.post("/api/search/cases", json={"case_id": "frankenstein", "name": "F"})
    client.post("/api/search/cases/frankenstein/load", json={"text": "CHAPTER 1\n\nVictor built a zebra-quartz creature.\n", "filename": "f.txt"})
    attach(client, {"README.md": README.encode()})
    r = client.post(f"{G}/ask", json={"question": "Victor creature zebra quartz"}, headers={"X-Sherlock-Session": TOK_A}).json()
    assert r["provenance"] == [] and "creature" not in r["text"]


def test_reattach_replaces_and_detach_removes(client: TestClient) -> None:
    h = {"X-Sherlock-Session": TOK_A}
    attach(client, {"README.md": README.encode(), "vault.py": SECRET.encode()})
    attach(client, {"README.md": README.encode(), "src/fish.py": CODE.encode()})
    r = client.post(f"{G}/ask", json={"question": "zebra quartz passphrase vault"}, headers=h).json()
    assert r["provenance"] == []
    assert client.post(f"{G}/detach", headers=h).json() == {"state": "detached"}
    assert client.post(f"{G}/detach", headers=h).status_code == 200
    assert client.get(f"{G}/status", headers=h).status_code == 404
    assert client.post(f"{G}/ask", json={"question": "fish"}, headers=h).status_code == 404
