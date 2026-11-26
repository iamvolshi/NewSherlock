"""Deterministic corpus view for the Sherlock search service.

Pure functions, no I/O and no model calls. For one text corpus they build, in
the order Sherlock works: passages (entries), the 50,000-foot overview, the
noun list, the noun graph, and lexical retrieval over the passages.

shortcut: nouns are capitalised words found mid-sentence (single words only),
and the graph is same-passage co-occurrence. A tagger or an entity model would
be better; that needs a model change, which this service does not make.
"""

from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from typing import Any

__all__ = [
    "AUTHORITY_SOURCE",
    "build_entries",
    "build_k_entries",
    "build_graph",
    "build_nouns",
    "build_overview",
    "confidence",
    "search",
    "strip_gutenberg",
    "tokens",
]

AUTHORITY_SOURCE = 2  # same authority the KATIE writer gives source-file fields
PASSAGE_WORDS = 110
MAX_EXCERPT = 1200

_HEADING = re.compile(
    r"^\s*(letter|chapter)\s+([0-9]+|[ivxlc]+)\.?\s*$", re.IGNORECASE
)
_WORD = re.compile(r"[A-Za-z][A-Za-z'\u2019-]*")
_SENT_SPLIT = re.compile(r"(?<=[.!?])\s+")

STOP = frozenset(
    "a about after again all also am an and any are as at be because been before "
    "being but by can could did do does doing down during each few for from had has "
    "have having he her here hers him his how i if in into is it its me more most my "
    "no nor not of on once only or other our out over own same she should so some such "
    "than that the their them then there these they this those through to too under "
    "until up very was we were what when where which while who whom why will with would "
    "you your said shall may might must upon one ye thou thee thy".split()
)
_TITLES = frozenset("mr mrs miss madame monsieur professor dr lord sir lady saint st".split())
_PREPS = frozenset("in at near from toward towards across".split())
_PERSON_NEXT = frozenset(
    "was had said replied who has would could is did asked cried answered "
    "exclaimed continued".split()
)
_NOT_NOUN = frozenset(
    "I Chapter Letter Gutenberg Project Mr Mrs Miss Dr Sir St Yes No Oh But And "
    "The A An In It He She They We You His Her Their If As So When What How Why "
    "Heaven God Nature".split()
)


def tokens(text: str) -> list[str]:
    """Lowercase, stemmed, stop-word-free terms of ``text``."""
    out = []
    for w in _WORD.findall(text.lower().replace("\u2019", "'")):
        w = w.strip("'-")
        if len(w) < 2 or w in STOP:
            continue
        out.append(_stem(w))
    return out


def _norm(w: str) -> str:
    """Strip quote marks and a possessive so "Clerval's" counts as Clerval."""
    w = w.strip("'-")
    return re.sub("['\u2019]s$", "", w)


def _stem(w: str) -> str:
    for suf in ("ing", "ed", "es", "ly", "s"):
        if w.endswith(suf) and len(w) - len(suf) >= 4:
            return w[: -len(suf)]
    return w


def _clip(text: str, n: int = MAX_EXCERPT) -> str:
    text = " ".join(text.split())
    return text if len(text) <= n else text[: n - 1].rstrip() + "\u2026"


def _paragraphs(text: str) -> list[tuple[int, str]]:
    """(char offset, paragraph text) for each blank-line separated block."""
    out = []
    for m in re.finditer(r"\S(?:.*?\S)?(?=\n\s*\n|\s*\Z)", text, re.DOTALL):
        out.append((m.start(), m.group(0)))
    return out


def _split_long(para: str, limit: int) -> list[str]:
    """Split a paragraph into chunks of about ``limit`` words on sentence ends."""
    chunks: list[str] = []
    cur: list[str] = []
    n = 0
    for sent in _SENT_SPLIT.split(para):
        w = len(sent.split())
        if cur and n + w > limit:
            chunks.append(" ".join(cur))
            cur, n = [], 0
        cur.append(sent)
        n += w
    if cur:
        chunks.append(" ".join(cur))
    return chunks


_G_START = re.compile(r"^\s*\*\*\* ?START OF (?:THE|THIS) PROJECT GUTENBERG[^\n]*\n", re.MULTILINE)
_G_END = re.compile(
    r"^\s*(?:End of (?:the )?Project Gutenberg|\*\*\* ?END OF (?:THE|THIS) PROJECT GUTENBERG)",
    re.IGNORECASE | re.MULTILINE,
)


def strip_gutenberg(text: str) -> tuple[str, int]:
    """Cut the Project Gutenberg licence header and footer.

    Returns (clean text, char offset of the clean text inside ``text``) so
    passage offsets still point into the original file. Text with no markers
    comes back unchanged.
    """
    start = 0
    m = _G_START.search(text)
    if m:
        start = m.end()
    e = _G_END.search(text, start)
    return text[start : e.start() if e else len(text)], start


def build_k_entries(raw: Any) -> list[dict[str, Any]]:
    """Index rows from a K-record: ``{"entries": [...]}`` or a bare list.

    Each K entry has ``kid`` ("K-0001"), ``authority``, ``what``, ``why``,
    ``quote``, ``when``, ``source`` (the book section). Raises ValueError on a
    row that lacks a kid or authority, so a bad file fails loudly.
    """
    rows = raw.get("entries") if isinstance(raw, dict) else raw
    if not isinstance(rows, list):
        raise ValueError("k_record must be a list of entries or {'entries': [...]}")
    out: list[dict[str, Any]] = []
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("k_record entry is not an object")
        label = str(r.get("kid", "")).strip()
        digits = re.sub(r"\D", "", label)
        if not digits or not isinstance(r.get("authority"), int):
            raise ValueError(f"k_record entry needs kid and integer authority: {label or 'missing kid'}")
        what, why, quote = (str(r.get(k) or "").strip() for k in ("what", "why", "quote"))
        full = " ".join(x for x in (what, why, quote) if x)
        if not full:
            continue
        section = str(r.get("source") or "K-record")
        out.append(
            {
                "kid": int(digits),
                "kid_label": label,
                "kind": "k_entry",
                "subject": section,
                "authority": r["authority"],
                "source": "k_record",
                "section": section,
                "words": len(full.split()),
                "excerpt": _clip(what + (f' Quote: "{quote}"' if quote else "")),
                "_full": full,
            }
        )
    return out


def build_entries(text: str, source: str) -> list[dict[str, Any]]:
    """Split ``text`` into numbered passages tagged with their section."""
    entries: list[dict[str, Any]] = []
    section, kind = "Front matter", "front"
    for off, para in _paragraphs(text):
        h = _HEADING.match(para)
        if h:
            section = f"{h.group(1).title()} {h.group(2).upper()}"
            kind = h.group(1).lower()
            continue
        for chunk in _split_long(para, PASSAGE_WORDS):
            entries.append(
                {
                    "kid": len(entries) + 1,
                    "subject": section,
                    "authority": AUTHORITY_SOURCE,
                    "source": source,
                    "section": section,
                    "kind": kind,
                    "offset": off,
                    "words": len(chunk.split()),
                    "excerpt": _clip(chunk),
                    "_full": chunk,
                }
            )
    return entries


def public_entry(e: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in e.items() if not k.startswith("_") and k not in ("kind", "words")}


def build_overview(entries: list[dict[str, Any]], case_id: str, source: str) -> dict[str, Any]:
    sections: list[dict[str, Any]] = []
    for e in entries:
        if not sections or sections[-1]["name"] != e["section"]:
            sections.append(
                {
                    "name": e["section"],
                    "kind": e["kind"] if e["kind"] in ("letter", "chapter", "front") else "other",
                    "start_kid": e["kid"],
                    "end_kid": e["kid"],
                    "word_count": 0,
                    "opening": _clip(e["_full"], 200),
                }
            )
        sections[-1]["end_kid"] = e["kid"]
        sections[-1]["word_count"] += e["words"]
    terms = Counter(t for e in entries for t in tokens(e["_full"]))
    return {
        "case_id": case_id,
        "source": source,
        "word_count": sum(e["words"] for e in entries),
        "char_count": sum(len(e["_full"]) for e in entries),
        "entry_count": len(entries),
        "sections": sections,
        "top_terms": [{"term": t, "count": c} for t, c in terms.most_common(25)],
        "opening_excerpt": entries[0]["excerpt"] if entries else "",
        "closing_excerpt": entries[-1]["excerpt"] if entries else "",
        "built_by": "deterministic",
    }


def build_nouns(entries: list[dict[str, Any]], case_id: str, limit: int = 150) -> dict[str, Any]:
    cap: Counter[str] = Counter()
    low: Counter[str] = Counter()
    kids: dict[str, list[int]] = defaultdict(list)
    title_hits: Counter[str] = Counter()
    prep_hits: Counter[str] = Counter()
    person_next: Counter[str] = Counter()
    for e in entries:
        text = e["_full"]
        for m in _WORD.finditer(text):
            w = _norm(m.group(0))
            if not w:
                continue
            before = text[: m.start()].rstrip()
            sentence_start = (not before) or before[-1] in ".!?\"\u201c\u2018"
            if w[0].islower():
                low[w] += 1
                continue
            if sentence_start or w in _NOT_NOUN or len(w) < 3 or w.isupper():
                continue
            cap[w] += 1
            if not kids[w] or kids[w][-1] != e["kid"]:
                kids[w].append(e["kid"])
            prev = before.split()[-1].lower().strip(".,;:") if before else ""
            if prev in _TITLES:
                title_hits[w] += 1
            if prev in _PREPS:
                prep_hits[w] += 1
            nxt = text[m.end():].split(None, 1)
            if nxt and nxt[0].lower().strip(".,;:") in _PERSON_NEXT:
                person_next[w] += 1
    nouns = []
    for w, n in cap.items():
        if n < 2 or low[w] >= n:  # also common as a lower-case word: not a proper noun
            continue
        if title_hits[w] or person_next[w] / n >= 0.15:
            kind = "person"
        elif prep_hits[w] / n >= 0.35:
            kind = "place"
        else:
            kind = "other"
        nouns.append(
            {"noun": w, "kind": kind, "count": n, "first_kid": kids[w][0], "kids": kids[w][:20]}
        )
    nouns.sort(key=lambda x: (-x["count"], x["noun"]))
    nouns = nouns[:limit]
    return {"case_id": case_id, "count": len(nouns), "nouns": nouns}


def build_graph(
    entries: list[dict[str, Any]], nouns: dict[str, Any], case_id: str, top: int = 40
) -> dict[str, Any]:
    nodes = nouns["nouns"][:top]
    names = {n["noun"] for n in nodes}
    pair_kids: dict[tuple[str, str], list[int]] = defaultdict(list)
    for e in entries:
        present = sorted(w for w in {_norm(x) for x in _WORD.findall(e["_full"])} if w in names)
        for i, a in enumerate(present):
            for b in present[i + 1:]:
                pair_kids[(a, b)].append(e["kid"])
    edges = [
        {"source": a, "target": b, "weight": len(k), "kids": k[:10]}
        for (a, b), k in pair_kids.items()
        if len(k) >= 2
    ]
    edges.sort(key=lambda x: (-x["weight"], x["source"], x["target"]))
    linked = {x for ed in edges for x in (ed["source"], ed["target"])}
    return {
        "case_id": case_id,
        "nodes": [
            {"id": n["noun"], "label": n["noun"], "kind": n["kind"], "count": n["count"]}
            for n in nodes
            if n["noun"] in linked
        ],
        "edges": edges,
        "built_by": "deterministic co-occurrence of nouns in one passage",
    }


def _index(entries: list[dict[str, Any]]) -> tuple[list[Counter[str]], dict[str, int], float]:
    docs = [Counter(tokens(e["_full"])) for e in entries]
    df: dict[str, int] = defaultdict(int)
    for d in docs:
        for t in d:
            df[t] += 1
    avg = (sum(sum(d.values()) for d in docs) / len(docs)) if docs else 1.0
    return docs, df, avg


def search(entries: list[dict[str, Any]], query: str, limit: int = 10) -> list[tuple[float, dict[str, Any]]]:
    """BM25 over passages. Ties break on lower KID, so results are deterministic."""
    q = list(dict.fromkeys(tokens(query)))
    if not q or not entries:
        return []
    docs, df, avg = _index(entries)
    n = len(entries)
    scored = []
    for e, d in zip(entries, docs):
        ln = sum(d.values()) or 1
        s = 0.0
        for t in q:
            f = d.get(t, 0)
            if f:
                idf = math.log(1 + (n - df[t] + 0.5) / (df[t] + 0.5))
                s += idf * f * 2.2 / (f + 1.2 * (0.25 + 0.75 * ln / avg))
        if s > 0:
            scored.append((round(s, 4), e))
    scored.sort(key=lambda x: (-x[0], x[1]["kid"]))
    return scored[:limit]


def confidence(entry: dict[str, Any], query: str) -> float:
    """Share of the question's distinct terms found in the passage."""
    q = set(tokens(query))
    if not q:
        return 0.0
    return round(len(q & set(tokens(entry["_full"]))) / len(q), 2)
