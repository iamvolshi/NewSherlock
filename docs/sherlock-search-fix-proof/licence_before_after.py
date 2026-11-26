"""Licence-text query before/after. Run once per code tree via PYTHONPATH.
usage: python licence_before_after.py LABEL OUT.json   (before = 96a9b5e src, after = fixed src)"""
import json
import sys
import tempfile
from pathlib import Path

from fastapi.testclient import TestClient

from sherlock.api import create_app

I = Path(r"D:\kiroween-trifecta\_inputs\frankenstein")
txt = (I / "frankenstein.txt").read_text("utf-8-sig", errors="replace")
b = "/api/search"
queries = ["Project Gutenberg license donation", "How does Mary Shelley use Walton's letters as a frame?",
           "donation Foundation tax deductible"]
with tempfile.TemporaryDirectory() as t, TestClient(create_app(case_store=Path(t), static_dir=None)) as c:
    c.post(b + "/cases", json={"case_id": "f", "name": "f"})
    st = c.post(b + "/cases/f/load", json={"text": txt, "filename": "frankenstein.txt"}).json()
    out = {"label": sys.argv[1], "entry_count": st["entry_count"], "queries": []}
    for q in queries:
        r = c.post(b + "/cases/f/retrieve", json={"query": q, "limit": 3}).json()["results"]
        out["queries"].append({"query": q, "top3": [{"kid": x["kid"], "section": x["section"], "excerpt": x["excerpt"][:140]} for x in r]})
json.dump(out, open(sys.argv[2], "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for x in out["queries"]:
    print(x["query"])
    for h in x["top3"]:
        print("  ", h["kid"], h["section"], "|", h["excerpt"][:100])
