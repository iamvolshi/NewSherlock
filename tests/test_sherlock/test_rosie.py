"""Rosie relay: pairing, status words, read-only boundary, isolation, caps, provenance."""

from __future__ import annotations

import threading
import time
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from sherlock import rosie
from sherlock.api import create_app

R = "/api/rosie"
TOK_A, TOK_B = "a" * 40, "b" * 40
README = "# Lanternfish\n\nLanternfish is a tiny tool that counts glowing fish in the harbor.\n"
CODE = "def count_fish(net):\n    \"\"\"Return the number of glowing fish caught in the net.\"\"\"\n    return len(net)\n"
SECRET = "def vault_door():\n    return 'zebra-quartz-passphrase hidden in the vault'\n"


def S(tok: str = TOK_A) -> dict[str, str]:
    return {"X-Sherlock-Session": tok}


def B(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
def client(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("SHERLOCK_SEARCH_API_KEY", raising=False)
    monkeypatch.setenv("SHERLOCK_SEARCH_CORS_ORIGINS", "https://iamvolshi.github.io")
    with TestClient(create_app(case_store=tmp_path, static_dir=None)) as c:
        yield c


def pair(c: TestClient, tok: str = TOK_A, name: str = "Sam-Laptop") -> str:
    code = c.post(f"{R}/pair", headers=S(tok)).json()["code"]
    r = c.post(f"{R}/agent/redeem", json={"code": code, "machine_name": name, "rosie_version": "0.1.0"})
    assert r.status_code == 200, r.text
    return r.json()["machine_token"]


def ingest(c: TestClient, mt: str, files: dict[str, str], tok: str = TOK_A, folder: str = "C:\\notes") -> dict[str, Any]:
    r = c.post(f"{R}/agent/folder", json={"folder": folder}, headers=B(mt))
    assert r.status_code == 202, r.text
    iid = r.json()["ingest_id"]
    r = c.post(f"{R}/agent/files", json={"ingest_id": iid, "files": [{"path": p, "text": t} for p, t in files.items()]}, headers=B(mt))
    assert r.status_code == 200, r.text
    r = c.post(f"{R}/agent/finish", json={"ingest_id": iid, "skipped": {}}, headers=B(mt))
    if r.status_code != 202:
        return c.get(f"{R}/status", headers=S(tok)).json()
    for _ in range(300):
        st = c.get(f"{R}/status", headers=S(tok)).json()
        if st["state"] in ("ready", "failed"):
            return st
        time.sleep(0.05)
    raise AssertionError("ingest did not finish")


# ---- pairing ----

def test_pair_redeem_gives_token_and_code_is_single_use(client: TestClient) -> None:
    code = client.post(f"{R}/pair", headers=S()).json()["code"]
    assert len(code) == 9 and code[4] == "-"
    body = {"code": code.lower().replace("-", ""), "machine_name": "Sam-Laptop"}
    r = client.post(f"{R}/agent/redeem", json=body)
    assert r.status_code == 200 and len(r.json()["machine_token"]) >= 40
    again = client.post(f"{R}/agent/redeem", json=body)
    assert again.status_code == 400 and again.json()["detail"]["error"] == "invalid_code"
    assert client.get(f"{R}/status", headers=S()).json()["machine"]["name"] == "Sam-Laptop"


def test_expired_and_replaced_codes_fail(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    first = client.post(f"{R}/pair", headers=S()).json()["code"]
    client.post(f"{R}/pair", headers=S())  # a new code replaces the open one
    assert client.post(f"{R}/agent/redeem", json={"code": first, "machine_name": "x"}).status_code == 400
    monkeypatch.setattr(rosie, "CODE_TTL", -1)
    old = client.post(f"{R}/pair", headers=S()).json()["code"]
    assert client.post(f"{R}/agent/redeem", json={"code": old, "machine_name": "x"}).status_code == 400


def test_wrong_codes_are_rate_limited(client: TestClient) -> None:
    for _ in range(rosie.FAIL_LIMIT):
        assert client.post(f"{R}/agent/redeem", json={"code": "ZZZZ-ZZZZ", "machine_name": "x"}).status_code == 400
    r = client.post(f"{R}/agent/redeem", json={"code": "ZZZZ-ZZZZ", "machine_name": "x"})
    assert r.status_code == 429 and r.headers["retry-after"] == "30"


def test_repair_revokes_old_machine_and_unpair_revokes(client: TestClient) -> None:
    old = pair(client)
    new = pair(client, name="Sam-Desktop")
    assert client.get(f"{R}/agent/poll?wait=1", headers=B(old)).status_code == 401
    assert client.get(f"{R}/agent/poll?wait=1", headers=B(new)).status_code == 200
    assert client.post(f"{R}/unpair", headers=S()).json() == {"state": "not_paired"}
    r = client.get(f"{R}/agent/poll?wait=1", headers=B(new))
    assert r.status_code == 401 and r.json()["detail"]["error"] == "invalid_machine_token"
    assert client.get(f"{R}/status", headers=S()).json()["state"] == "not_paired"


def test_agent_routes_need_a_token(client: TestClient) -> None:
    assert client.get(f"{R}/agent/poll?wait=1").json()["detail"]["error"] == "missing_machine_token"
    assert client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B("nope")).status_code == 401
    assert client.get(f"{R}/status").status_code == 401


# ---- status words, commands ----

def test_status_states_in_plain_words(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    assert client.get(f"{R}/status", headers=S()).json()["state"] == "not_paired"
    mt = pair(client)
    st = client.get(f"{R}/status", headers=S()).json()
    assert (st["state"], st["connection"]) == ("connected", "connected") and "choose a folder" in st["message"].lower()
    monkeypatch.setattr(rosie, "AWAKE_S", -1)
    st = client.get(f"{R}/status", headers=S()).json()
    assert st["state"] == "asleep" and st["message"].startswith("Rosie is asleep")
    r = client.post(f"{R}/choose-folder", headers=S())
    assert r.status_code == 409 and r.json()["detail"]["error"] == "rosie_asleep"
    monkeypatch.setattr(rosie, "AWAKE_S", 45)
    client.get(f"{R}/agent/poll?wait=1", headers=B(mt))
    assert client.post(f"{R}/choose-folder", headers=S()).status_code == 202
    assert client.get(f"{R}/status", headers=S()).json()["state"] == "choosing_folder"
    st = ingest(client, mt, {"README.md": README, "a.py": CODE})
    assert st["state"] == "ready" and st["files_read"] == 2 and st["passages"] >= 2 and "Ready. 2 files read" in st["message"]
    monkeypatch.setattr(rosie, "AWAKE_S", -1)  # asleep after the read: files stay and questions work
    st = client.get(f"{R}/status", headers=S()).json()
    assert st["state"] == "ready" and st["connection"] == "asleep" and "folder is still here" in st["message"]
    assert client.post(f"{R}/ask", json={"question": "fish"}, headers=S()).status_code == 200


def test_not_paired_choose_folder_and_poll_delivers_command(client: TestClient) -> None:
    assert client.post(f"{R}/choose-folder", headers=S()).json()["detail"]["error"] == "not_paired"
    mt = pair(client)
    got: list[Any] = []
    t = threading.Thread(target=lambda: got.append(client.get(f"{R}/agent/poll?wait=5", headers=B(mt)).json()))
    t.start()
    time.sleep(0.3)
    start = time.time()
    client.post(f"{R}/choose-folder", headers=S())
    t.join(4)
    assert time.time() - start < 3 and [c["type"] for c in got[0]["commands"]] == ["choose_folder"]
    assert client.get(f"{R}/agent/poll?wait=1", headers=B(mt)).json()["commands"] == []  # delivered once


def test_only_get_and_post_routes_exist(client: TestClient) -> None:
    methods = {m for r in client.app.routes if getattr(r, "path", "").startswith(R) for m in r.methods} - {"HEAD", "OPTIONS"}
    assert methods == {"GET", "POST"}  # no PUT / DELETE / PATCH anywhere


def test_queued_commands_have_no_paths(client: TestClient) -> None:
    mt = pair(client)
    client.post(f"{R}/choose-folder", headers=S())
    client.post(f"{R}/detach", headers=S())
    cmds = client.get(f"{R}/agent/poll?wait=1", headers=B(mt)).json()["commands"]
    assert [c["type"] for c in cmds] == ["choose_folder", "detach"]
    assert all(set(c) == {"id", "type"} for c in cmds)


# ---- read-only boundary, caps, binary skip ----

@pytest.mark.parametrize("path", ["../etc/passwd", "/etc/passwd", "C:/Windows/x.txt", "a\\b.txt", "a/../b.txt", "a//b.txt", "./a.txt", "a\x00b.txt", ""])
def test_hostile_paths_are_rejected(client: TestClient, path: str) -> None:
    mt = pair(client)
    iid = client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(mt)).json()["ingest_id"]
    r = client.post(f"{R}/agent/files", json={"ingest_id": iid, "files": [{"path": path, "text": "hello world"}]}, headers=B(mt)).json()
    assert r["accepted"] == 0 and r["rejected"][0]["reason"] == "bad_path"


def test_binary_and_ignored_are_skipped_and_counted(client: TestClient) -> None:
    mt = pair(client)
    files = {"README.md": README, "logo.png": "text but png", "bin/x.dat": "x", "node_modules/m/i.js": "var a=1;",
             "nul.txt": "ab\x00cd", "empty.txt": "  \n", "package-lock.json": "{}"}
    st = ingest(client, mt, files)
    assert st["state"] == "ready" and st["files_read"] == 1
    assert st["skipped"] == {"binary": 3, "ignored_dir": 2, "empty": 1}


def test_caps(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(rosie.CAPS, "max_file_bytes", 100)
    monkeypatch.setitem(rosie.CAPS, "max_files", 2)
    mt = pair(client)
    iid = client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(mt)).json()["ingest_id"]
    files = [{"path": "big.txt", "text": "w " * 100}, {"path": "a.txt", "text": "alpha beta"}, {"path": "b.txt", "text": "gamma delta"},
             {"path": "c.txt", "text": "epsilon zeta"}, {"path": "a.txt", "text": "again again"}]
    r = client.post(f"{R}/agent/files", json={"ingest_id": iid, "files": files}, headers=B(mt)).json()
    assert [x["reason"] for x in r["rejected"]] == ["too_large", "over_file_cap", "duplicate"] and r["full"] is True
    assert client.get(f"{R}/status", headers=S()).json()["truncated"] is True


def test_total_cap_and_request_size(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(rosie.CAPS, "max_total_bytes", 30)
    mt = pair(client)
    iid = client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(mt)).json()["ingest_id"]
    files = [{"path": "a.txt", "text": "x" * 20}, {"path": "b.txt", "text": "y" * 20}]
    r = client.post(f"{R}/agent/files", json={"ingest_id": iid, "files": files}, headers=B(mt)).json()
    assert [x["reason"] for x in r["rejected"]] == ["over_total_cap"]
    big = client.post(f"{R}/agent/files", content=b"{" + b" " * 1_600_000 + b"}", headers=B(mt))
    assert big.status_code == 413


def test_no_text_files_and_stalled_reader(client: TestClient, monkeypatch: pytest.MonkeyPatch) -> None:
    mt = pair(client)
    st = ingest(client, mt, {"x.png": "png"})
    assert st["state"] == "failed" and st["error"]["code"] == "no_text_files"
    iid = client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(mt)).json()["ingest_id"]
    assert iid
    monkeypatch.setattr(rosie, "STALL_S", -1)
    st = client.get(f"{R}/status", headers=S()).json()
    assert st["state"] == "failed" and st["error"]["code"] == "rosie_went_away"
    assert client.post(f"{R}/ask", json={"question": "q"}, headers=S()).status_code == 409


# ---- isolation ----

def test_users_are_isolated(client: TestClient) -> None:
    ma, mb = pair(client, TOK_A, "A-PC"), pair(client, TOK_B, "B-PC")
    ingest(client, ma, {"README.md": README, "vault.py": SECRET}, TOK_A)
    assert client.get(f"{R}/status", headers=S(TOK_B)).json()["state"] == "connected"
    r = client.post(f"{R}/ask", json={"question": "zebra quartz passphrase vault"}, headers=S(TOK_B))
    assert r.status_code == 404 and r.json()["detail"]["error"] == "no_folder_attached"
    ingest(client, mb, {"other.py": CODE}, TOK_B)
    a = client.post(f"{R}/ask", json={"question": "zebra quartz passphrase vault"}, headers=S(TOK_A)).json()
    b = client.post(f"{R}/ask", json={"question": "zebra quartz passphrase vault"}, headers=S(TOK_B)).json()
    assert any("vault.py" == p["path"] for p in a["provenance"]) and not any("zebra" in p["excerpt"] for p in b["provenance"])
    # B's machine cannot touch A's ingest, and an unknown ingest id is refused
    ia = client.post(f"{R}/agent/folder", json={"folder": "again"}, headers=B(ma)).json()["ingest_id"]
    r = client.post(f"{R}/agent/files", json={"ingest_id": ia, "files": [{"path": "evil.txt", "text": "pwn"}]}, headers=B(mb))
    assert r.status_code == 404 and r.json()["detail"]["error"] == "unknown_ingest"
    # the case is invisible to the generic search routes
    assert client.get("/api/search/cases").json() in ([], {"cases": []}) or all(not str(c).startswith("ro-") for c in client.get("/api/search/cases").json())
    import hashlib
    cid = "ro-" + hashlib.sha256(TOK_A.encode()).hexdigest()[:32]
    assert client.post(f"/api/search/cases/{cid}/ask", json={"question": "vault"}).status_code == 404
    assert client.get(f"/api/search/cases/{cid}").status_code == 404


def test_machine_token_and_session_token_are_not_stored(client: TestClient, tmp_path: Path) -> None:
    mt = pair(client)
    ingest(client, mt, {"README.md": README})
    blob = "".join(p.read_text(encoding="utf-8", errors="ignore") for p in tmp_path.rglob("*.json"))
    assert mt not in blob and TOK_A not in blob


# ---- provenance, answers, detach ----

def test_answer_has_machine_path_and_kid(client: TestClient) -> None:
    mt = pair(client)
    ingest(client, mt, {"README.md": README, "src/app.py": CODE})
    out = client.post(f"{R}/ask", json={"question": "How many glowing fish are in the net?"}, headers=S()).json()
    top = out["provenance"][0]
    assert top["machine"] == "Sam-Laptop" and top["path"] == "src/app.py" and top["folder"] == "C:\\notes"
    assert top["kid"] >= 1 and top["source"] == "Sam-Laptop:src/app.py" and top["section"] == "src/app.py"
    assert "repo" not in top and out["folder"]["machine"] == "Sam-Laptop"


def test_detach_removes_files_keeps_pairing(client: TestClient) -> None:
    mt = pair(client)
    ingest(client, mt, {"README.md": README})
    assert client.post(f"{R}/detach", headers=S()).json() == {"state": "detached"}
    assert client.post(f"{R}/detach", headers=S()).status_code == 200  # safe to repeat
    assert client.post(f"{R}/ask", json={"question": "fish"}, headers=S()).json()["detail"]["error"] == "no_folder_attached"
    st = client.get(f"{R}/status", headers=S()).json()
    assert st["machine"]["name"] == "Sam-Laptop" and st["state"] == "connected" and st["files_read"] == 0
    assert [c["type"] for c in client.get(f"{R}/agent/poll?wait=1", headers=B(mt)).json()["commands"]] == ["detach"]


def test_second_folder_replaces_first_and_busy_for_others(client: TestClient) -> None:
    ma, mb = pair(client, TOK_A), pair(client, TOK_B, "B-PC")
    ingest(client, ma, {"README.md": README})
    ingest(client, ma, {"vault.py": SECRET}, folder="D:\\other")
    out = client.post(f"{R}/ask", json={"question": "zebra quartz vault"}, headers=S()).json()
    assert out["provenance"][0]["path"] == "vault.py" and out["provenance"][0]["folder"] == "D:\\other"
    client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(ma))  # A is reading now
    r = client.post(f"{R}/agent/folder", json={"folder": "y"}, headers=B(mb))
    assert r.status_code == 429 and r.json()["detail"]["error"] == "busy"
    assert client.post(f"{R}/agent/folder", json={"folder": "x"}, headers=B(ma)).json()["detail"]["error"] == "ingest_in_progress"


def test_cors_for_the_app_origin(client: TestClient) -> None:
    h = {"Origin": "https://iamvolshi.github.io", "Access-Control-Request-Method": "POST",
         "Access-Control-Request-Headers": "x-sherlock-session,content-type"}
    r = client.options(f"{R}/pair", headers=h)
    assert r.status_code == 200 and r.headers["access-control-allow-origin"] == "https://iamvolshi.github.io"
    assert client.options(f"{R}/pair", headers={**h, "Origin": "https://evil.example"}).status_code == 400
