"""
Multi-Point Dataflow Verification Suite for NL2SQL Service.

Verifies every intermediate stage from intake to answer synthesis:
1. Intent Classification & Routing (intent_router.py)
2. Dynamic Schema Linking (schema_linker.py)
3. LLM SQL Generation Prompt Construction (sql_generator.py & prompts.py)
4. Native C++ Station Scope Enforcement (station_scope.py & native_station_scope.so)
5. MySQL Relational Query Execution (db/connection.py & lookup_cache.py)
6. Natural Language Answer Formatting (prompts.py & answer_formatter.py)
7. Full Pipeline E2E Stream & Output Fencing (pipeline/query_pipeline.py & routers/chat.py)
"""

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from main import app
from pipeline.intent_router import IntentRouter
from pipeline.schema_linker import select_relevant_tables
from llm.sql_generator import generate_sql
from pipeline.station_scope import enforce_station_scope
from db.connection import execute_query
from llm.answer_formatter import format_answer
from pipeline.query_pipeline import run_pipeline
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
async def test_point1_intent_classification():
    """Point 1: Verify intent router classifies analytical NL2SQL queries."""
    q = "Show me all open robbery cases registered in South Circle last month"
    router = IntentRouter()
    classification = router.classify(q)
    assert classification.intent.name in ("ANALYTICAL", "SEMANTIC")


@pytest.mark.anyio
async def test_point2_schema_linking():
    """Point 2: Verify schema linker selects appropriate relational tables."""
    q = "Show me all open robbery cases registered in South Circle last month"
    tables, assumptions = select_relevant_tables(q)
    assert isinstance(tables, list)
    assert "CaseMaster" in tables
    assert "CaseStatusMaster" in tables or "CrimeSubHead" in tables


@pytest.mark.anyio
async def test_point3_sql_generation(officer_context):
    """Point 3: Verify LLM SQL generation constructs valid prompt and parses SQL query."""
    q = "Show me all open cases registered"
    tables = ["CaseMaster", "CaseStatusMaster"]
    mock_sql = "SELECT cm.CaseMasterID FROM CaseMaster AS cm JOIN CaseStatusMaster AS csm ON csm.CaseStatusID = cm.CaseStatusID WHERE csm.CaseStatusName = 'Open' LIMIT 50"

    with patch("llm.sql_generator.call_llm", new=AsyncMock(return_value=mock_sql)):
        sql, attempts = await generate_sql(q, tables, [], officer=officer_context)
        assert isinstance(sql, str)
        assert sql.strip().upper().startswith("SELECT")
        assert "FROM" in sql.upper()
        assert attempts >= 1


@pytest.mark.anyio
async def test_point4_station_scope_enforcement(officer_context):
    """Point 4: Verify native C++ station scope AST enforcer injects PoliceStationID predicate."""
    raw_sql = "SELECT cm.CaseMasterID, cm.CrimeNo FROM CaseMaster AS cm LIMIT 50"
    scoped_sql, was_scoped, _ = await enforce_station_scope(raw_sql, officer_context, question="test")
    assert "WHERE" in scoped_sql.upper()
    assert "cm.PoliceStationID" in scoped_sql or "PoliceStationID" in scoped_sql
    assert str(officer_context["unit_id"]) in scoped_sql


@pytest.mark.anyio
async def test_point5_mysql_execution(officer_context):
    """Point 5: Verify MySQL database query execution against AWS RDS MySQL."""
    sql = f"SELECT cm.CaseMasterID, cm.CrimeNo FROM CaseMaster AS cm WHERE cm.PoliceStationID = {officer_context['unit_id']} LIMIT 5"
    rows = await execute_query(sql)
    assert isinstance(rows, list)


@pytest.mark.anyio
async def test_point6_answer_synthesis(officer_context):
    """Point 6: Verify LLM answer formatting returns executive prose summary."""
    q = "Show me all open cases"
    sql = "SELECT cm.CaseMasterID FROM CaseMaster AS cm WHERE cm.PoliceStationID = 19"
    sample_rows = [{"CaseMasterID": 101, "CrimeNo": "Cr. No. 12/2026", "Status": "Open"}]
    mock_answer = "Retrieved 1 open case registered at Koramangala PS."

    with patch("llm.answer_formatter.call_llm", new=AsyncMock(return_value=mock_answer)):
        answer = await format_answer(q, sample_rows, [], [], officer=officer_context, sql=sql)
        assert isinstance(answer, str)
        assert answer == mock_answer


@pytest.mark.anyio
async def test_point7_full_nl2sql_pipeline(officer_context):
    """Point 7: Verify end-to-end run_pipeline execution produces response object."""
    q = "How many open cases are at my station?"
    mock_sql = "SELECT COUNT(*) as count FROM CaseMaster AS cm WHERE cm.PoliceStationID = 19"
    mock_answer = "There are 25 open cases recorded at your station."

    with patch("llm.sql_generator.call_llm", new=AsyncMock(return_value=mock_sql)), \
         patch("llm.answer_formatter.call_llm", new=AsyncMock(return_value=mock_answer)):
        res = await run_pipeline(question=q, history=[], officer=officer_context)
        assert res is not None
        assert isinstance(res.answer_text, str)
        assert res.error is None


def test_point8_http_nl2sql_endpoint(auth_token):
    """Point 8: Verify HTTP SSE endpoint streams events for natural language prompt."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}
    params = {"question": "How many open cases are at my station?", "session_id": "test-nl2sql-e2e-1"}

    mock_sql = "SELECT COUNT(*) as count FROM CaseMaster AS cm WHERE cm.PoliceStationID = 19"
    mock_answer = "There are 25 open cases recorded at your station."

    with patch("llm.sql_generator.call_llm", new=AsyncMock(return_value=mock_sql)), \
         patch("llm.answer_formatter.call_llm", new=AsyncMock(return_value=mock_answer)):
        res = client.get("/api/chat/stream", params=params, headers=headers)
        assert res.status_code == 200
        text = res.text
        assert "data:" in text
        assert "done" in text
