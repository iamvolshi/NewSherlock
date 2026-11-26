"""Seam-shaped views of a search case's own record (see the contract doc).

Pure functions. Entries are the passages intake registered; nothing is invented.
"""

from __future__ import annotations

import hashlib
from typing import Any

from sherlock.katie_writer import build_account_id

__all__ = ["account_ids", "chat_turn", "group_by_subject", "to_seam_entries"]

LIVE_FOREVER = "253402300799000"  # 9999-12-31 in Unix ms: the interval has no end


def to_seam_entries(entries: list[dict[str, Any]], case_id: str, loaded_ms: int) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    prev = ""
    for e in entries:
        prev_next = hashlib.sha256(f"{prev}|{e['kid']}|{e['_full']}".encode()).hexdigest()
        out.append(
            {
                "id": f"e-{e['kid']}",
                "kid": e["kid"],
                "subject": e["subject"],
                "state": "confirmed",
                "authority": e["authority"],
                "pool": case_id,
                "k_start": str(loaded_ms),
                "t_time": str(loaded_ms),
                "e_time": str(loaded_ms),
                "k_time": LIVE_FOREVER,
                "evidence": e["_full"],
                "reason": f"ingested from {e['source']}, {e['section']}",
                "prev_hash": prev,
            }
        )
        prev = prev_next
    return out


def group_by_subject(rows: list[dict[str, Any]]) -> dict[str, list[dict[str, Any]]]:
    fields: dict[str, list[dict[str, Any]]] = {}
    for r in rows:
        fields.setdefault(r["subject"], []).append(r)
    return fields


def account_ids(case_id: str, source: str) -> set[str]:
    return {case_id, build_account_id(source)}


def chat_turn(message: str, ask: dict[str, Any]) -> dict[str, Any]:
    """ChatTurn from an ask result: retrieval only, no model, no persona."""
    reply, links = "", []
    for p in ask["provenance"]:
        label = p.get("kid_label") or str(p["kid"])
        tag = f"[KID {label}, {p['section']}]"
        if reply:
            reply += " "
        links.append(
            {"start": len(reply.encode("utf-16-le")) // 2, "end": (len(reply.encode("utf-16-le")) + len(tag.encode("utf-16-le"))) // 2,
             "kid": p["kid"], "subject": p["section"], "entry_id": f"k-{p['kid']}" if p.get("kind") == "k_entry" else f"e-{p['kid']}"}
        )
        reply += f"{tag} {p['excerpt']}"
    return {
        "message": message,
        "known": ask["state"] == "found",
        "step": None,
        "total_steps": 0,
        "engines": {
            "arche": {"reply": reply},
            "erie": ask if ask["state"] == "found" else None,
            "elle": None,
            "elle_promoted": None,
            "lessons_in_prompt": {"subjects": [], "injected": [], "held": []},
            "katie": [],
        },
        "links": links,
    }
