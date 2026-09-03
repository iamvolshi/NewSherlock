"""Durable local case library for Sherlock.

A thin layer over the existing OCME-015 ``FileSherlockRepository`` that
organizes one repository file per case alongside a shared durable ERIE
EvidenceStore and a small index for fast listing. It owns no case semantics:
it only maps a case id (a canonical ERIE investigation id) to a repository file
and records lightweight metadata.

```text
.sherlock/
  cases/
    case_<case_id>.json
  dockets/
    case_<case_id>.json
  evidence/
    erie-store.json
  index.json
```

The ``dockets/`` directory holds case-local durable ERIE Docket repositories
(one file per case). Dockets are reference-only compilations: the files never
contain evidence content, source content, answer content, or custody chains.
"""

from __future__ import annotations

import json
import os
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from sherlock.exceptions import SherlockValidationError
from sherlock.repository import SherlockRepositoryError

__all__ = ["CaseLibrary", "CaseMeta"]

_INDEX_NAME = "index.json"
_CASE_PREFIX = "case_"
_CASE_SUFFIX = ".json"
_EVIDENCE_NAME = "erie-store.json"


@dataclass(frozen=True)
class CaseMeta:
    """Lightweight metadata for a persisted case, read from the index.

    ``owner_id`` is the verified creator identity (Firebase ``uid``) recorded
    at case-creation time. An empty string means the case predates the
    ownership contract; such cases are not accessible through the
    authenticated API — they fail closed until ownership is resolved
    separately.
    """

    case_id: str
    name: str
    workspace_id: str
    path: str
    state: str
    evidence_count: int
    owner_id: str = ""


class CaseLibrary:
    """One local case library rooted at ``root``."""

    def __init__(self, root: str | os.PathLike[str]) -> None:
        self.root = Path(root)
        self.cases_dir = self.root / "cases"
        self.dockets_dir = self.root / "dockets"
        self.evidence_dir = self.root / "evidence"
        self.index_path = self.root / _INDEX_NAME
        self._index_lock = threading.RLock()
        self.cases_dir.mkdir(parents=True, exist_ok=True)
        self.dockets_dir.mkdir(parents=True, exist_ok=True)
        self.evidence_dir.mkdir(parents=True, exist_ok=True)

    def evidence_store_path(self) -> str:
        """Return the shared durable ERIE EvidenceStore path for all cases."""
        return str(self.evidence_dir / _EVIDENCE_NAME)

    def case_path(self, case_id: str) -> Path:
        """Return the repository file path for a case id."""
        return self.cases_dir / f"{_CASE_PREFIX}{case_id}{_CASE_SUFFIX}"

    def docket_store_path(self, case_id: str) -> Path:
        """Return the case-local durable ERIE Docket repository file path."""
        return self.dockets_dir / f"{_CASE_PREFIX}{case_id}{_CASE_SUFFIX}"

    def exists(self, case_id: str) -> bool:
        """Return whether a case id has a persisted repository file."""
        return self.case_path(case_id).exists()

    def _load_index(self) -> dict[str, dict[str, Any]]:
        if not self.index_path.exists():
            return {}
        try:
            raw = self.index_path.read_text(encoding="utf-8")
        except OSError as exc:
            raise SherlockRepositoryError(
                f"cannot read case index {self.index_path}: {exc}"
            ) from None
        try:
            data = json.loads(raw) if raw.strip() else {}
        except ValueError as exc:
            raise SherlockRepositoryError(
                f"case index {self.index_path} is malformed: {exc}"
            ) from None
        if not isinstance(data, dict):
            raise SherlockRepositoryError("case index must be an object.")
        return data

    def _persist_index(self, records: dict[str, dict[str, Any]]) -> None:
        self.index_path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(records, indent=2, sort_keys=True) + "\n"
        temporary = self.index_path.with_name(self.index_path.name + ".tmp")
        try:
            temporary.write_text(text, encoding="utf-8")
            os.replace(temporary, self.index_path)
        except OSError as exc:
            raise SherlockRepositoryError(
                f"cannot write case index {self.index_path}: {exc}"
            ) from None

    def register(
        self,
        case_id: str,
        name: str,
        workspace_id: str,
        evidence_count: int,
        *,
        state: str = "open",
        owner_id: str = "",
    ) -> None:
        """Record or refresh a case in the index."""
        with self._index_lock:
            records = self._load_index()
            existing = records.get(case_id) or {}
            records[case_id] = {
                "name": name,
                "workspace_id": workspace_id,
                "evidence_count": evidence_count,
                "state": state,
                # Re-registration (idempotent reopen) never strips an
                # already-recorded owner.
                "owner_id": existing.get("owner_id") or owner_id,
            }
            self._persist_index(records)

    def update(self, case_id: str, **fields: Any) -> None:
        """Update mutable metadata fields for an indexed case."""
        with self._index_lock:
            records = self._load_index()
            if case_id not in records:
                raise SherlockValidationError(
                    f"case {case_id!r} is not in the library index."
                )
            records[case_id].update(fields)
            self._persist_index(records)

    def list_cases(self) -> list[CaseMeta]:
        """Return all indexed cases, sorted by case id."""
        with self._index_lock:
            records = self._load_index()
        cases: list[CaseMeta] = []
        for case_id in sorted(records):
            record = records[case_id]
            cases.append(
                CaseMeta(
                    case_id=case_id,
                    name=record.get("name", case_id),
                    workspace_id=record.get("workspace_id", ""),
                    path=str(self.case_path(case_id)),
                    state=record.get("state", "closed"),
                    evidence_count=int(record.get("evidence_count", 0)),
                    owner_id=record.get("owner_id", ""),
                )
            )
        return cases

    def get_meta(self, case_id: str) -> CaseMeta | None:
        """Return metadata for a case id, or None if unknown."""
        with self._index_lock:
            records = self._load_index()
        record = records.get(case_id)
        if record is None:
            return None
        return CaseMeta(
            case_id=case_id,
            name=record.get("name", case_id),
            workspace_id=record.get("workspace_id", ""),
            path=str(self.case_path(case_id)),
            state=record.get("state", "closed"),
            evidence_count=int(record.get("evidence_count", 0)),
            owner_id=record.get("owner_id", ""),
        )
