"""Contract drift tests for the Docket API documentation (OCME-031).

A narrow tripwire keeping three surfaces synchronized:

- the live FastAPI route surface (`sherlock.api.create_app`)
- the prose contract (`docs/api/DOCKET-INDEX-FILTERS.md`)
- the OpenAPI-style schema contract (`docs/api/DOCKET-INDEX-SCHEMA.md`)

These tests do not restate behavior suites, do not generate OpenAPI, do not
parse every sentence, and do not pin every error message string. They fail
when documented filters/fields/paths/status codes disappear from either the
implementation or the documentation.
"""

from __future__ import annotations

from pathlib import Path

import pytest
from fastapi.routing import APIRoute

from sherlock.api import create_app
from sherlock.auth import get_current_user

ROOT = Path(__file__).resolve().parents[2]
README_DOC = ROOT / "README.md"
FILTER_DOC = ROOT / "docs" / "api" / "DOCKET-INDEX-FILTERS.md"
SCHEMA_DOC = ROOT / "docs" / "api" / "DOCKET-INDEX-SCHEMA.md"

DOCKET_INDEX_PATH = "/api/cases/{case_id}/dockets"
DOCKET_PROVENANCE_PATH = "/api/cases/{case_id}/dockets/{docket_id}/provenance"

DOCKET_INDEX_FILTERS = (
    "target",
    "unresolved",
    "status",
    "source_id",
    "evidence_id",
    "parent_docket_id",
    "has_parent",
    "revision",
    "retrieval_context_id",
    "has_retrieval_context",
    "derived_output_id",
    "has_derived_outputs",
)

DOCKET_INDEX_ENTRY_FIELDS = (
    "docket_id",
    "target",
    "member_evidence_ids",
    "source_ids",
    "retrieval_context_id",
    "parent_docket_id",
    "unresolved",
    "derived_output_ids",
    "revision",
)

DOCKET_INDEX_RESPONSE_FIELDS = (
    "case_id",
    "count",
    "dockets",
)

DOCKET_PROVENANCE_FIELDS = (
    "available",
    "docket_id",
    "custody",
)

REQUIRED_SCHEMA_NAMES = (
    "DocketIndexResponse",
    "DocketIndexEntry",
    "DocketIndexFilter",
    "DocketProvenanceResponse",
    "DocketCustody",
    "DocketCustodyNode",
    "DocketCustodyEdge",
    "ErrorResponse",
)

CONFLICT_PAIRS = (
    "unresolved=true + status=resolved → 400",
    "unresolved=false + status=unresolved → 400",
    "parent_docket_id=<id> + has_parent=false → 400",
    "retrieval_context_id=<ref> + has_retrieval_context=false → 400",
    "derived_output_id=<ref> + has_derived_outputs=false → 400",
)


@pytest.fixture(scope="module")
def app(tmp_path_factory: pytest.TempPathFactory) -> object:
    """Build the API application without starting its lifespan."""
    built = create_app(
        case_store=tmp_path_factory.mktemp("drift-case-store"), static_dir=None
    )
    built.dependency_overrides[get_current_user] = lambda: {
        "uid": "test-user-a", "email": "a@test.example", "name": "Test A"
    }
    return built


def route_for(app: object, path: str) -> APIRoute:
    matches = [
        route
        for route in app.routes  # type: ignore[attr-defined]
        if isinstance(route, APIRoute)
        and route.path == path
        and route.methods is not None
        and "GET" in route.methods
    ]
    assert len(matches) == 1
    return matches[0]


def read_doc(path: Path) -> str:
    assert path.exists()
    return path.read_text(encoding="utf-8")


def compact(text: str) -> str:
    return " ".join(text.split())


def test_docket_contract_docs_exist() -> None:
    assert FILTER_DOC.exists()
    assert SCHEMA_DOC.exists()


def test_docket_contract_docs_list_live_paths() -> None:
    prose_doc = read_doc(FILTER_DOC)
    schema_doc = read_doc(SCHEMA_DOC)
    assert f"GET {DOCKET_INDEX_PATH}" in prose_doc
    assert f"GET {DOCKET_PROVENANCE_PATH}" in prose_doc
    assert f"{DOCKET_INDEX_PATH}:" in schema_doc
    assert f"{DOCKET_PROVENANCE_PATH}:" in schema_doc


def test_live_docket_routes_exist(app: object) -> None:
    index_route = route_for(app, DOCKET_INDEX_PATH)
    provenance_route = route_for(app, DOCKET_PROVENANCE_PATH)
    assert index_route.methods is not None
    assert provenance_route.methods is not None
    assert set(index_route.methods) == {"GET"}
    assert set(provenance_route.methods) == {"GET"}
    assert "case_id" in {
        param.name for param in index_route.dependant.path_params
    }
    assert {"case_id", "docket_id"} <= {
        param.name for param in provenance_route.dependant.path_params
    }


def test_live_docket_index_route_exposes_documented_filters(app: object) -> None:
    route = route_for(app, DOCKET_INDEX_PATH)
    query_names = {param.name for param in route.dependant.query_params}
    assert set(DOCKET_INDEX_FILTERS) <= query_names


def test_contract_docs_list_all_docket_filters() -> None:
    prose_doc = read_doc(FILTER_DOC)
    schema_doc = read_doc(SCHEMA_DOC)
    for name in DOCKET_INDEX_FILTERS:
        assert name in prose_doc
        assert name in schema_doc


def test_contract_docs_list_entry_and_response_fields() -> None:
    prose_doc = read_doc(FILTER_DOC)
    schema_doc = read_doc(SCHEMA_DOC)
    for name in DOCKET_INDEX_ENTRY_FIELDS:
        assert name in prose_doc
        assert name in schema_doc
    for name in DOCKET_INDEX_RESPONSE_FIELDS:
        assert name in prose_doc
        assert name in schema_doc
    for name in DOCKET_PROVENANCE_FIELDS:
        assert name in schema_doc


def test_schema_doc_defines_required_component_schemas() -> None:
    schema_doc = read_doc(SCHEMA_DOC)
    for schema_name in REQUIRED_SCHEMA_NAMES:
        assert schema_name in schema_doc


def test_schema_doc_documents_status_responses() -> None:
    schema_doc = read_doc(SCHEMA_DOC)
    assert schema_doc.count('"200"') >= 2
    assert schema_doc.count('"400"') >= 2
    assert schema_doc.count('"404"') >= 2
    for response_name in (
        "DocketIndexOk",
        "DocketProvenanceOk",
        "BadRequest",
        "NotFound",
    ):
        assert response_name in schema_doc


def test_prose_contract_preserves_conflict_rules() -> None:
    prose_doc = compact(read_doc(FILTER_DOC))
    for conflict in CONFLICT_PAIRS:
        assert conflict in prose_doc


def test_contract_docs_preserve_reference_only_boundaries() -> None:
    prose_doc = compact(read_doc(FILTER_DOC))
    schema_doc = compact(read_doc(SCHEMA_DOC))
    assert "references and metadata only" in prose_doc
    assert "Listing is discovery." in prose_doc
    assert "Inspection is explanation." in prose_doc
    assert (
        "It does not return evidence content, source content, answer content, "
        "retrieval context content, or derived output content."
    ) in prose_doc
    assert "not generated from FastAPI" in schema_doc
    assert "not a runtime OpenAPI file" in schema_doc
    assert (
        "The prose contract lives in `docs/api/DOCKET-INDEX-FILTERS.md`"
        in schema_doc
    )
    assert "Future filters must remain deterministic stored-field filters" in prose_doc


def test_readme_links_docket_contract_docs() -> None:
    readme = read_doc(README_DOC)
    assert "docs/api/DOCKET-INDEX-FILTERS.md" in readme
    assert "docs/api/DOCKET-INDEX-SCHEMA.md" in readme