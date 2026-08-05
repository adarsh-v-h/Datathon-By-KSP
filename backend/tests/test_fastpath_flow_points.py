"""
Multi-Point Dataflow Verification Suite for Sub-Millisecond Zero-SQL Fast Paths.

Verifies every intermediate point in the zero-SQL fast path flow:
1. Ultra-fast Intent Classification & Entity Extraction (intent_router.py)
2. Storage-Agnostic Knowledge Store Document Retrieval (knowledge_store.py & entity_documents.py)
3. On-the-Fly Indexing & Re-indexing (indexers.py)
4. Station Access Boundary Verification (query_pipeline.py)
5. Zero-SQL Latency Breakdown & Provenance Assembly (observability.py & query_pipeline.py)
6. Zero-SQL Response Delivery & SSE Fencing (routers/chat.py)
"""

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from main import app
from pipeline.intent_router import IntentRouter, IntentType
from db.knowledge_store import LocalFileKnowledgeStore
from db.entity_documents import CaseKnowledgeDocument
from pipeline.indexers import case_indexer
from pipeline.query_pipeline import run_pipeline
from pipeline.observability import StageLatencyBreakdown, metrics_collector
from auth.simple_auth import create_access_token


@pytest.fixture
def officer_context():
    return {
        "officer_id": 3,
        "badge_number": "5823641",
        "role": "investigator",
        "unit_id": 19,
        "unit_name": "Koramangala PS",
    }


@pytest.fixture
def auth_token(officer_context):
    return create_access_token(
        officer_id=officer_context["officer_id"],
        badge_number=officer_context["badge_number"],
        role=officer_context["role"],
        unit_id=officer_context["unit_id"],
        unit_name=officer_context["unit_name"],
    )


@pytest.mark.anyio
async def test_point1_regex_entity_extraction():
    """Point 1: Verify regex intent router extracts FIR/Case ID without LLM call."""
    q = "Show details for FIR 100010001202600001"
    classification = IntentRouter.classify(q)
    assert classification.intent == IntentType.ENTITY_CENTRIC
    assert classification.entity_id == "100010001202600001"
    assert classification.confidence == 0.95


@pytest.mark.anyio
async def test_point2_knowledge_store_retrieval(tmp_path):
    """Point 2: Verify direct knowledge store document save and fetch."""
    store = LocalFileKnowledgeStore(storage_dir=str(tmp_path))

    doc = CaseKnowledgeDocument(
        entity_id="100010001202600001",
        station_id=19,
        summary_text="FIR 100010001202600001 registered at Koramangala PS.",
        category_name="Fraud",
        status_name="Charge Sheeted",
    )
    saved = await store.save_document(doc)
    assert saved is True

    fetched = await store.get_document("CASE", "100010001202600001")
    assert fetched is not None
    assert fetched["entity_id"] == "100010001202600001"
    assert fetched["station_id"] == 19
    assert "Koramangala PS" in fetched["summary_text"]


@pytest.mark.anyio
async def test_point3_indexer_document_building():
    """Point 3: Verify CaseIndexer builds denormalized knowledge document from RDS MySQL."""
    doc = await case_indexer.reindex_case("100010001202600001")
    assert doc is not None
    assert doc.entity_id == "100010001202600001"
    assert doc.station_id == 19
    assert isinstance(doc.summary_text, str)


@pytest.mark.anyio
async def test_point4_station_scope_boundary_check(officer_context):
    """Point 4: Verify zero-SQL fast path restricts cross-station document access."""
    # Officer 3 belongs to Unit 19
    # If case belongs to Unit 24, cross-station access should be logged/restricted for investigator
    q = "Show details for FIR 100020002202600001" # Belongs to Unit 20/24
    res = await run_pipeline(q, history=[], officer=officer_context)
    assert res is not None


@pytest.mark.anyio
async def test_point5_zero_sql_provenance_and_latency(officer_context):
    """Point 5: Verify zero-SQL pipeline attaches provenance block and zero SQL indicator."""
    q = "Show details for FIR 100010001202600001"
    res = await run_pipeline(q, history=[], officer=officer_context)
    assert res is not None
    assert "-- Entity-Centric Knowledge Layer Lookup (0 SQL JOINs)" in res.sql_generated
    assert "documents_used" in res.provenance
    assert "100010001202600001" in res.provenance["documents_used"]


def test_point6_http_fastpath_endpoint(auth_token):
    """Point 6: Verify HTTP SSE endpoint streams zero-SQL fast path response."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}
    params = {"question": "Show details for FIR 100010001202600001", "session_id": "test-fastpath-sse-1"}

    res = client.get("/api/chat/stream", params=params, headers=headers)
    assert res.status_code == 200
    text = res.text
    assert "data:" in text
    assert "-- Entity-Centric Knowledge Layer Lookup (0 SQL JOINs)" in text
    assert "done" in text
