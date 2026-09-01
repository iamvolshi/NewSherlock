"""Sherlock evidence-grounded reasoning service.

Sherlock coordinates; ERIE reasons. This service runs Sherlock's executable
EpiRAG path first. If ERIE retrieval returns no support for uploaded archive
exports, Sherlock falls back to a deterministic archive-evidence pass so direct
follow-up questions about discovered terms remain evidence-bound instead of
collapsing to unsupported.
"""

from __future__ import annotations

import html
import json
import re
from collections import Counter
from dataclasses import dataclass
from difflib import SequenceMatcher
from enum import StrEnum
from typing import Any

from erie.api.evidence import Evidence, EvidenceSet
from erie.api.intelligence import InferenceRequest, InferenceResult
from erie.docket import DocketedAnswer, DocketRepository

from sherlock.exceptions import SherlockValidationError
from sherlock.investigation import (
    InvestigationContext,
    find_evidence_in_store,
    validate_investigation_context,
)
from sherlock.provenance import (
    attach_docket_to_inference_result,
    provenance_failure_reason,
)
from sherlock.retrieval import (
    retrieve as _retrieve,
)

__all__ = [
    "ReasoningResultView",
    "ReasoningStatus",
    "reason",
]


class ReasoningStatus(StrEnum):
    """Outcome of a Sherlock reasoning operation."""

    SUCCESS = "success"
    NO_SUPPORT = "no_support"


@dataclass(frozen=True)
class ReasoningResultView:
    """Sherlock's immutable application view of an ERIE inference result."""

    question: str
    output: str = ""
    evidence_ids: tuple[str, ...] = ()
    result_count: int = 0
    status: ReasoningStatus = ReasoningStatus.SUCCESS
    claims: tuple[str, ...] = ()
    docketed_answer: DocketedAnswer | None = None
    provenance_error: str | None = None


_ARCHIVE_OVERVIEW_WORDS = {
    "about", "topic", "topics", "theme", "themes", "mostly", "most", "main",
    "summary", "summarize", "conversation", "conversations", "chat", "chats",
    "talk", "discuss", "discussing",
}

_CONVERSATION_WORDS = {"conversation", "conversations", "chat", "chats"}

_STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "but", "by", "for", "if", "in",
    "is", "it", "its", "of", "on", "or", "so", "the", "to", "was", "were",
    "about", "after", "again", "also", "because", "been", "before", "being",
    "between", "could", "does", "doing", "done", "from", "have", "here",
    "into", "just", "like", "more", "most", "much", "need", "only", "over",
    "same", "should", "some", "than", "that", "their", "them", "then", "there",
    "these", "they", "this", "those", "through", "what", "when", "where", "which",
    "while", "with", "would", "your", "youre", "conversation", "conversations",
    "message", "messages", "content", "assistant", "user", "role", "title", "text",
    "null", "true", "false", "tell", "tells", "told", "know", "make", "made",
    "give", "show", "explain", "detail", "details", "root", "provider", "google",
    "locale", "picture", "email", "http", "https", "static", "deepseek", "avatar",
    "user-avatar", "gmail", "com", "en_us", "name", "id", "type", "value",
}

_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_-]{2,}")
_JUNK_TOKEN_RE = re.compile(r"t\d{2,}$|[a-f0-9]{16,}$", re.IGNORECASE)
_URL_RE = re.compile(r"https?://\S+")
_EMAIL_RE = re.compile(r"\b[\w.+-]+@[\w.-]+\.[A-Za-z]{2,}\b")
_UUID_RE = re.compile(
    r"\b[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}\b",
    re.IGNORECASE,
)
_JSON_TITLE_RE = re.compile(
    r'"(?:conversation_title|title|name|subject)"\s*:\s*"([^"]{3,160})"',
    re.IGNORECASE,
)


def _close_enough(left: str, right: str) -> bool:
    if left == right or left in right or right in left:
        return True
    if min(len(left), len(right)) < 5:
        return False
    return SequenceMatcher(None, left, right).ratio() >= 0.82


def _question_words(question: str) -> tuple[str, ...]:
    return tuple(_WORD_RE.findall(str(question or "").lower()))


def _has_conversation_intent(words: tuple[str, ...]) -> bool:
    for word in words:
        if word in _CONVERSATION_WORDS or word.startswith("convers"):
            return True
        if any(_close_enough(word, target) for target in _CONVERSATION_WORDS):
            return True
    return False


def _has_overview_intent(words: tuple[str, ...]) -> bool:
    for word in words:
        if word in _ARCHIVE_OVERVIEW_WORDS:
            return True
        if any(_close_enough(word, target) for target in _ARCHIVE_OVERVIEW_WORDS):
            return True
    return False


def _is_archive_overview_question(question: str) -> bool:
    words = _question_words(question)
    if not words:
        return False
    return _has_conversation_intent(words) and _has_overview_intent(words)


def _is_pronoun_followup(question: str) -> bool:
    words = tuple(word for word in _question_words(question) if word not in _STOPWORDS)
    normalized = str(question or "").strip().lower().rstrip("?.! ")
    return not words and normalized in {
        "what is it", "what is this", "what is that", "whats it", "what's it",
        "what's this", "whats this", "what does it mean", "what does this mean",
    }


_ARCHIVE_EVIDENCE_HEADER = "SHERLOCK extracted archive evidence"


def _evidence_metadata(evidence: Evidence) -> dict[str, Any]:
    metadata = getattr(evidence, "metadata", None)
    return metadata if isinstance(metadata, dict) else {}


def _archive_evidence_text(evidence: Evidence) -> str:
    """Return the readable stored text of an evidence object for the fallback.

    Eligible evidence is any already-stored ``Evidence.content`` that is safely
    readable as text: archive-extracted entries (which keep their wrapper
    handling downstream) and directly uploaded text files alike. Binary
    evidence is excluded via ``content_encoding == "base64"``, so no text is
    ever manufactured from binary content, and no filesystem reads occur here —
    only text already present in the evidence store is inspected.
    """
    content = getattr(evidence, "content", "")
    if not isinstance(content, str) or not content.strip():
        return ""
    metadata = _evidence_metadata(evidence)
    if metadata.get("content_encoding") == "base64":
        return ""
    return content


def _snippet_body(text: str) -> str:
    """Prefer extracted archive content over the wrapper header for snippets.

    Archive-entry evidence content is stored as a header/metadata block
    followed by a blank line and the original inner text. The header lines
    (``Archive:``, ``Archive entry:``, ...) frequently share query terms with
    the question, so without preferring the inner text they consume the limited
    per-evidence snippet budget before any answer passage is reached. This
    helper returns the inner text when an archive header is present and leaves
    all other content unchanged.
    """
    if text.startswith(_ARCHIVE_EVIDENCE_HEADER) and "\n\n" in text:
        return text.split("\n\n", 1)[1]
    return text


def _flatten_json_strings(value: Any, out: list[str]) -> None:
    if isinstance(value, dict):
        title = value.get("title") or value.get("name") or value.get("conversation_title")
        if isinstance(title, str) and title.strip():
            out.append(title)
        role = value.get("role") or value.get("author") or value.get("sender")
        content = (
            value.get("content")
            or value.get("text")
            or value.get("message")
            or value.get("body")
            or value.get("prompt")
            or value.get("response")
        )
        if isinstance(content, str) and content.strip():
            prefix = f"{role}: " if isinstance(role, str) and role.strip() else ""
            out.append(prefix + content)
        for key, child in value.items():
            if key in {
                "title", "name", "conversation_title", "role", "author", "sender",
                "content", "text", "message", "body", "prompt", "response",
            }:
                continue
            _flatten_json_strings(child, out)
        return
    if isinstance(value, list):
        for child in value:
            _flatten_json_strings(child, out)
        return
    if isinstance(value, str) and value.strip():
        out.append(value)


def _extract_topic_text(raw_text: str) -> str:
    text = raw_text.strip()
    if not text:
        return ""
    payload = text.split("\n\n", 1)[1] if text.startswith("SHERLOCK extracted archive evidence") and "\n\n" in text else text
    first_object = payload.find("{")
    first_array = payload.find("[")
    starts = [index for index in (first_object, first_array) if index >= 0]
    if starts:
        payload_candidate = payload[min(starts):].strip()
        try:
            parsed = json.loads(payload_candidate)
            flattened: list[str] = []
            _flatten_json_strings(parsed, flattened)
            if flattened:
                return "\n".join(flattened)
        except (json.JSONDecodeError, TypeError, ValueError):
            pass
    return text


def _topic_terms(text: str) -> Counter[str]:
    counter: Counter[str] = Counter()
    for word in _WORD_RE.findall(text.lower()):
        if word in _STOPWORDS:
            continue
        if len(word) > 40 or _JUNK_TOKEN_RE.fullmatch(word):
            continue
        counter[word] += 1
    return counter


def _query_terms(question: str) -> tuple[str, ...]:
    terms = []
    for word in _WORD_RE.findall(str(question or "").lower()):
        if word not in _STOPWORDS and len(word) <= 40 and not _JUNK_TOKEN_RE.fullmatch(word):
            terms.append(word)
    return tuple(dict.fromkeys(terms))


def _clean_snippet(value: str) -> str:
    compact = html.unescape(" ".join(str(value or "").strip().split()))
    if not compact:
        return ""
    title_match = _JSON_TITLE_RE.search(compact)
    if title_match:
        candidate = title_match.group(1).strip()
        if candidate and not candidate.lower().startswith(("http", "static.deepseek")):
            return candidate[:160]
    if compact.startswith(("{", "[")):
        return ""
    compact = _URL_RE.sub("", compact)
    compact = _EMAIL_RE.sub("[email]", compact)
    compact = _UUID_RE.sub("", compact)
    compact = re.sub(r"[{}\[\]<>]+", " ", compact)
    compact = re.sub(r"\s+", " ", compact).strip(" ,:;/-")
    if len(compact) < 24:
        return ""
    return compact[:220]


def _sentence_snippets(text: str, terms: tuple[str, ...], *, max_snippets: int = 4) -> tuple[str, ...]:
    snippets: list[str] = []
    normalized_terms = tuple(term.lower() for term in terms)
    pieces = re.split(r"(?<=[.!?])\s+|\n+", text)
    for piece in pieces:
        compact = _clean_snippet(piece)
        if not compact:
            continue
        lowered = compact.lower()
        if any(term in lowered for term in normalized_terms):
            snippets.append(compact)
        if len(snippets) >= max_snippets:
            break
    return tuple(dict.fromkeys(snippets))


def _archive_payloads(context: InvestigationContext) -> tuple[tuple[str, str, Counter[str]], ...]:
    payloads: list[tuple[str, str, Counter[str]]] = []
    for evidence_id in context.workspace.evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            continue
        raw_text = _archive_evidence_text(evidence)
        if not raw_text:
            continue
        extracted = _extract_topic_text(raw_text)
        if not extracted.strip():
            continue
        payloads.append((evidence_id, extracted, _topic_terms(extracted)))
    return tuple(payloads)


def _archive_supported_result(
    context: InvestigationContext,
    question: str,
    *,
    limit: int,
    docket_repository: DocketRepository | None = None,
) -> ReasoningResultView | None:
    payloads = _archive_payloads(context)
    if not payloads:
        return None
    aggregate: Counter[str] = Counter()
    for _evidence_id, _text, terms in payloads:
        aggregate.update(terms)
    if not aggregate:
        return None

    query_terms = _query_terms(question)
    if _is_archive_overview_question(question):
        top_terms = [term for term, _ in aggregate.most_common(12)]
        output = (
            "The extracted archive evidence is queryable. The strongest recurring "
            "case themes are: "
            + ", ".join(top_terms[:10])
            + "."
        )
        evidence_ids = tuple(evidence_id for evidence_id, _text, _terms in payloads[: max(1, limit)])
        claims = tuple(top_terms[:10])
        return _view_from_archive_result(
            context,
            question,
            output,
            evidence_ids,
            claims,
            inspected=len(payloads),
            docket_repository=docket_repository,
        )

    subject_override = ""
    if not query_terms:
        if not _is_pronoun_followup(question):
            return None
        top_terms = [term for term, _ in aggregate.most_common(10)]
        if not top_terms:
            return None
        subject_override = top_terms[0]
        query_terms = (subject_override,)

    vocabulary = tuple(aggregate.keys())
    matched_terms: list[str] = []
    for term in query_terms:
        direct = [candidate for candidate in vocabulary if _close_enough(term, candidate)]
        if direct:
            matched_terms.extend(direct[:4])
    matched_terms = list(dict.fromkeys(matched_terms))
    if not matched_terms:
        return None

    supporting_ids: list[str] = []
    snippets: list[str] = []
    for evidence_id, text, terms in payloads:
        if not any(term in terms for term in matched_terms):
            continue
        supporting_ids.append(evidence_id)
        snippets.extend(_sentence_snippets(_snippet_body(text), tuple(matched_terms), max_snippets=2))
        if len(supporting_ids) >= limit:
            break
    if not supporting_ids:
        return None

    subject = subject_override or ", ".join(query_terms[:3])
    matched = ", ".join(matched_terms[:8])
    output_parts = [
        f"The archive contains evidence about {subject}.",
        f"Closest supported terms: {matched}.",
        f"Support appears in {len(supporting_ids)} extracted evidence item(s).",
    ]
    if snippets:
        output_parts.append("Representative titles/snippets: " + " / ".join(snippets[:4]))
    output = " ".join(output_parts)
    claims = tuple(matched_terms[:10])
    return _view_from_archive_result(
        context,
        question,
        output,
        tuple(supporting_ids),
        claims,
        inspected=len(payloads),
        docket_repository=docket_repository,
    )


def _view_from_archive_result(
    context: InvestigationContext,
    question: str,
    output: str,
    evidence_ids: tuple[str, ...],
    claims: tuple[str, ...],
    *,
    inspected: int,
    docket_repository: DocketRepository | None,
) -> ReasoningResultView:
    result = InferenceResult(
        output=output,
        evidence=EvidenceSet(
            items=tuple(
                evidence
                for evidence_id in evidence_ids
                if (evidence := find_evidence_in_store(context.evidence_store, evidence_id)) is not None
            )
        ),
        claims=claims,
    )
    docketed_answer = None
    provenance_error = None
    if docket_repository is not None:
        try:
            docketed_answer = attach_docket_to_inference_result(
                str(question).strip(),
                evidence_ids,
                result,
                docket_repository,
            )
        except Exception as exc:
            provenance_error = provenance_failure_reason(exc)
    return ReasoningResultView(
        question=str(question).strip(),
        output=output,
        evidence_ids=evidence_ids,
        result_count=inspected,
        status=ReasoningStatus.SUCCESS,
        claims=claims,
        docketed_answer=docketed_answer,
        provenance_error=provenance_error,
    )


def reason(
    context: InvestigationContext | None,
    question: str,
    *,
    limit: int = 10,
    docket_repository: DocketRepository | None = None,
) -> ReasoningResultView:
    """Reason over investigation-scoped evidence through ERIE."""
    if context is None:
        raise SherlockValidationError("Cannot reason on a None context.")
    if context.reasoning_engine is None:
        raise SherlockValidationError("No ERIE ReasoningEngine is available.")
    if not question or not str(question).strip():
        raise SherlockValidationError("A question is required.")
    if not isinstance(limit, int) or limit < 1:
        raise SherlockValidationError("Reasoning limit must be a positive integer.")

    context_result = validate_investigation_context(context)
    if not context_result.valid:
        message = (
            "; ".join(issue.message for issue in context_result.issues)
            if context_result.issues
            else "validation failed"
        )
        raise SherlockValidationError(f"investigation is invalid: {message}")

    normalized_question = str(question).strip()
    scoped = _retrieve(context, normalized_question, limit=limit)
    if scoped.result_count == 0:
        archive_fallback = _archive_supported_result(
            context,
            normalized_question,
            limit=limit,
            docket_repository=docket_repository,
        )
        if archive_fallback is not None:
            return archive_fallback

        docketed_answer: DocketedAnswer | None = None
        provenance_error: str | None = None
        if docket_repository is not None:
            try:
                empty_result = InferenceResult(output="", evidence=EvidenceSet(), claims=())
                docketed_answer = attach_docket_to_inference_result(
                    normalized_question,
                    (),
                    empty_result,
                    docket_repository,
                )
            except Exception as exc:
                provenance_error = provenance_failure_reason(exc)
        return ReasoningResultView(
            question=normalized_question,
            status=ReasoningStatus.NO_SUPPORT,
            docketed_answer=docketed_answer,
            provenance_error=provenance_error,
        )

    evidence_items = []
    for evidence_id in scoped.evidence_ids:
        evidence = find_evidence_in_store(context.evidence_store, evidence_id)
        if evidence is None:
            raise SherlockValidationError(
                f"supporting evidence {evidence_id!r} is unavailable in the ERIE Evidence Store."
            )
        evidence_items.append(evidence)
    evidence_set = EvidenceSet(items=tuple(evidence_items))

    request = InferenceRequest(prompt=normalized_question, evidence=evidence_set)
    try:
        result = context.reasoning_engine.infer(request)
    except Exception as exc:
        raise SherlockValidationError(f"ERIE reasoning failed: {exc}") from None

    if result.evidence != evidence_set:
        raise SherlockValidationError(
            "ERIE inference result is not grounded in the supplied evidence."
        )

    docketed_answer = None
    provenance_error = None
    if docket_repository is not None:
        try:
            docketed_answer = attach_docket_to_inference_result(
                normalized_question,
                scoped.evidence_ids,
                result,
                docket_repository,
            )
        except Exception as exc:
            provenance_error = provenance_failure_reason(exc)

    return ReasoningResultView(
        question=normalized_question,
        output=result.output,
        evidence_ids=scoped.evidence_ids,
        result_count=scoped.result_count,
        status=ReasoningStatus.SUCCESS,
        claims=tuple(result.claims),
        docketed_answer=docketed_answer,
        provenance_error=provenance_error,
    )
