"""Re-run the 24 Frankenstein questions on the fixed service (in-process).

usage: python run_24q_fixed.py OUT_DIR [--no-rerank]
Needs PYTHONPATH to the fixed worktree's src. Reads NIM_API_KEY from the env;
the key is never written anywhere. --no-rerank removes it (first-stage order).
"""
import json
import os
import sys
from pathlib import Path

from fastapi.testclient import TestClient

if "--no-rerank" in sys.argv:
    os.environ.pop("NIM_API_KEY", None)
from sherlock.api import create_app

I = Path(r"D:\kiroween-trifecta\_inputs\frankenstein")
OUT = Path(sys.argv[1])
OUT.mkdir(parents=True, exist_ok=True)
qs = json.loads((I / "questions.json").read_text("utf-8"))["questions"]
kr = json.loads((I / "k_record.json").read_text("utf-8"))
txt = (I / "frankenstein.txt").read_text("utf-8-sig", errors="replace")
b = "/api/search"
c = TestClient(create_app(case_store=OUT / "_store", static_dir=None))
c.__enter__()
c.post(b + "/cases", json={"case_id": "frankenstein", "name": "frankenstein"})
st = c.post(b + "/cases/frankenstein/load", json={"text": txt, "filename": "frankenstein.txt", "k_record": kr}).json()
print({k: st[k] for k in ("entry_count", "k_entry_count", "word_count", "ready")})
res = []
for q in qs:
    a = c.post(b + "/cases/frankenstein/ask", json={"question": q["question"]}).json()
    res.append({"id": q["id"], "question": q["question"], "key_facts": q["key_facts"],
                "expected": q["expected"], "ask": a})
json.dump({"case_status": st, "rerank_key_present": "NIM_API_KEY" in os.environ, "results": res},
          open(OUT / "results.json", "w", encoding="utf-8"), indent=1, ensure_ascii=False)
for r in res:
    a = r["ask"]
    print(r["id"], a["state"], a["status"], a["confidence"], a["ranked_by"], a["rerank"].get("error"),
          [p["kid_label"] for p in a["provenance"]])
