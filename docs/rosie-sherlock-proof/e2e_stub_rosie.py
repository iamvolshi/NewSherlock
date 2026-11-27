"""End-to-end proof on a real local socket: app side + a stub Rosie (stdlib only).

Run from the repo root:  python docs/rosie-sherlock-proof/e2e_stub_rosie.py
Starts Sherlock on 127.0.0.1 (free port, temp store), builds a small folder with a
binary and an ignored dir, pairs, polls, reads the folder, asks, detaches, unpairs.
"""
import hashlib
import json
import os
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SESSION = "proofsession" + "x" * 30


def call(base, method, path, body=None, headers=None, timeout=40):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body is not None else None,
                                 headers={"Content-Type": "application/json", **(headers or {})})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read() or b"{}")


def tree_hash(folder: Path) -> str:
    h = hashlib.sha256()
    for p in sorted(folder.rglob("*")):
        h.update(str(p.relative_to(folder)).encode())
        if p.is_file():
            h.update(p.read_bytes())
    return h.hexdigest()


class StubRosie(threading.Thread):
    """What the real Rosie does: pair once, long-poll, on choose_folder read a folder and upload."""

    def __init__(self, base, folder: Path, log):
        super().__init__(daemon=True)
        self.base, self.folder, self.log, self.token, self.stop = base, folder, log, None, False

    def pair(self, code):
        s, r = call(self.base, "POST", "/api/rosie/agent/redeem", {"code": code, "machine_name": "Proof-PC", "rosie_version": "stub-0.1"})
        assert s == 200, r
        self.token = r["machine_token"]
        self.log(f"Rosie paired: machine_id={r['machine_id']}, token saved ({len(self.token)} chars)")

    def run(self):
        auth = {"Authorization": f"Bearer {self.token}"}
        while not self.stop:
            s, r = call(self.base, "GET", "/api/rosie/agent/poll?wait=3", headers=auth)
            for c in r.get("commands", []):
                self.log(f"Rosie got command: {c['type']}")
                if c["type"] == "choose_folder":
                    self.upload(auth)

    def upload(self, auth):
        s, r = call(self.base, "POST", "/api/rosie/agent/folder", {"folder": str(self.folder)}, auth)
        iid, mine = r["ingest_id"], {}
        batch = []
        for p in sorted(self.folder.rglob("*")):
            if not p.is_file():
                continue
            rel = p.relative_to(self.folder).as_posix()
            data = p.read_bytes()
            try:
                batch.append({"path": rel, "text": data.decode("utf-8")})
            except UnicodeDecodeError:
                mine["binary"] = mine.get("binary", 0) + 1  # Rosie's own skip, reported at finish
        s, r = call(self.base, "POST", "/api/rosie/agent/files", {"ingest_id": iid, "files": batch}, auth)
        self.log(f"Rosie uploaded {len(batch)} files: accepted={r['accepted']} rejected={r['rejected']}")
        s, r = call(self.base, "POST", "/api/rosie/agent/finish", {"ingest_id": iid, "skipped": mine}, auth)
        self.log(f"Rosie finished: {s} {r}")


def main():
    out = []

    def log(m):
        print(m, flush=True)
        out.append(m)

    work = Path(tempfile.mkdtemp(prefix="rosie-proof-"))
    folder = work / "notes"
    (folder / "src").mkdir(parents=True)
    (folder / "node_modules" / "x").mkdir(parents=True)
    (folder / "README.md").write_text("# Harbor notes\n\nLanternfish are counted every night by the harbor tool.\n", encoding="utf-8")
    (folder / "src" / "count.py").write_text('def count_fish(net):\n    """Return how many glowing lanternfish are in the net."""\n    return len(net)\n', encoding="utf-8")
    (folder / "src" / "vault.py").write_text("def vault_door():\n    return 'zebra-quartz-passphrase is kept in the vault'\n", encoding="utf-8")
    (folder / "logo.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + bytes(range(256)))
    (folder / "data.bin").write_bytes(b"\xff\xfe\x00\x01" * 50)
    (folder / "node_modules" / "x" / "index.js").write_text("module.exports = 1;", encoding="utf-8")
    before = tree_hash(folder)

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    base = f"http://127.0.0.1:{port}"
    env = {**os.environ, "SHERLOCK_SEARCH_CORS_ORIGINS": "https://iamvolshi.github.io", "PYTHONPATH": str(ROOT / "src")}
    env.pop("SHERLOCK_SEARCH_API_KEY", None)
    code = ("import uvicorn,sys; from sherlock.api import create_app; "
            f"uvicorn.run(create_app(case_store=r'{work / 'store'}', static_dir=None), host='127.0.0.1', port={port}, log_level='warning')")
    srv = subprocess.Popen([sys.executable, "-c", code], env=env)
    try:
        for _ in range(100):
            try:
                urllib.request.urlopen(base + "/api/search/health", timeout=1)
                break
            except Exception:
                time.sleep(0.3)
        H = {"X-Sherlock-Session": SESSION}
        log(f"Sherlock on {base}")
        log(f"app: status before pairing -> {call(base, 'GET', '/api/rosie/status', headers=H)[1]['message']}")
        s, r = call(base, "POST", "/api/rosie/pair", headers=H)
        log(f"app: pairing code {r['code']} (valid {r['expires_in']}s)")
        rosie = StubRosie(base, folder, log)
        rosie.pair(r["code"])
        rosie.start()
        time.sleep(0.5)
        log(f"app: status -> {call(base, 'GET', '/api/rosie/status', headers=H)[1]['message']}")
        log(f"app: choose-folder -> {call(base, 'POST', '/api/rosie/choose-folder', headers=H)}")
        for _ in range(60):
            st = call(base, "GET", "/api/rosie/status", headers=H)[1]
            if st["state"] in ("ready", "failed"):
                break
            time.sleep(0.5)
        log(f"app: status -> state={st['state']} files_read={st['files_read']} skipped={st['skipped']} passages={st['passages']} :: {st['message']}")
        for q in ("Where is the passphrase kept?", "How many glowing lanternfish are in the net?"):
            s, a = call(base, "POST", "/api/rosie/ask", {"question": q}, H)
            top = a["provenance"][0]
            log(f"ask: {q!r} -> {a['status']} | machine={top['machine']} path={top['path']} KID {top['kid_label']} source={top['source']}")
            log(f"     excerpt: {top['excerpt'][:90]!r}")
        other = {"X-Sherlock-Session": "other" + "y" * 40}
        log(f"other person asks the same -> {call(base, 'POST', '/api/rosie/ask', {'question': 'passphrase'}, other)[1]['detail']['error']}")
        log(f"other person status -> {call(base, 'GET', '/api/rosie/status', headers=other)[1]['state']}")
        rosie.stop = True
        call(base, "POST", "/api/rosie/agent/bye", headers={"Authorization": f"Bearer {rosie.token}"})
        st = call(base, "GET", "/api/rosie/status", headers=H)[1]
        log(f"Rosie says bye -> state={st['state']} connection={st['connection']} :: {st['message']}")
        log(f"ask while asleep -> {call(base, 'POST', '/api/rosie/ask', {'question': 'passphrase vault'}, H)[0]}")
        log(f"choose-folder while asleep -> {call(base, 'POST', '/api/rosie/choose-folder', headers=H)[1]['detail']['error']}")
        log(f"detach -> {call(base, 'POST', '/api/rosie/detach', headers=H)[1]}; ask after -> {call(base, 'POST', '/api/rosie/ask', {'question': 'x'}, H)[1]['detail']['error']}")
        log(f"unpair -> {call(base, 'POST', '/api/rosie/unpair', headers=H)[1]}")
        log(f"old machine token after unpair -> {call(base, 'GET', '/api/rosie/agent/status', headers={'Authorization': f'Bearer {rosie.token}'})[1]['detail']['error']}")
        log(f"folder unchanged on disk (sha256 before == after): {before == tree_hash(folder)}")
    finally:
        srv.terminate()
    (Path(__file__).parent / "e2e-output.txt").write_text("\n".join(out) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
