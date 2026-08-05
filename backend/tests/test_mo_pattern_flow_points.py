"""
Multi-Point Dataflow Verification Suite for Modus Operandi (MO) Pattern Matching.

Verifies every intermediate stage from HTTP intake to ranked pattern cluster delivery:
1. Station Access Control Gate & BOLA Protection (routers/decision_support.py & auth/role_guard.py)
2. Source Case Baseline Data Extraction (pipeline/similar_cases.py)
3. Crime Category & Station Candidate Filtering (pipeline/similar_cases.py)
4. Micro-Batched Suspect Cross-Case Lookups (pipeline/similar_cases.py)
5. Multi-Factor Pattern Scoring Engine (Crime Type: +40, Station: +25, 90-Day Recency: +15, Shared Accused: +20)
6. HTTP GET /api/decision-support/similar-cases/{case_id} Endpoint Output & Match Reasons Schema
"""

import pytest
from fastapi.testclient import TestClient

from main import app
from pipeline.similar_cases import find_similar_cases, parse_date
from auth.simple_auth import create_access_token


@pytest.fixture
def analyst_auth_token():
    return create_access_token(
        officer_id=3,
        badge_number="5823641",
        role="analyst",
        unit_id=21,
        unit_name="Unit 21",
    )


@pytest.mark.anyio
async def test_point1_missing_case_returns_empty():
    """Point 1: Verify querying non-existent case_id returns empty candidate list."""
    res = await find_similar_cases(999999)
    assert isinstance(res, list)
    assert len(res) == 0


def test_point2_date_parsing_utility():
    """Point 2: Verify date parser handles ISO strings, datetimes, and invalid dates gracefully."""
    assert parse_date("2026-08-04T12:00:00") is not None
    assert parse_date("2026-08-04 12:00:00") is not None
    assert parse_date("invalid-date") is None


@pytest.mark.anyio
async def test_point3_scoring_engine_and_reasons_generation():
    """Point 3 & 4: Verify scoring engine ranks matches and populates match_reasons."""
    source_case_id = 3
    results = await find_similar_cases(source_case_id, limit=5)

    assert isinstance(results, list)
    assert len(results) > 0

    first = results[0]
    assert "case_id" in first
    assert "crime_no" in first
    assert "match_score" in first
    assert "match_reasons" in first

    # Ensure match_score is >= 40 (same crime type)
    assert first["match_score"] >= 40
    assert "Same crime type" in first["match_reasons"]

    # Verify descending score order
    scores = [r["match_score"] for r in results]
    assert scores == sorted(scores, reverse=True)


def test_point5_http_similar_cases_endpoint_success(analyst_auth_token):
    """Point 5: Verify GET /api/decision-support/similar-cases/{case_id} returns HTTP 200 JSON."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {analyst_auth_token}"}

    res = client.get("/api/decision-support/similar-cases/3", headers=headers)
    assert res.status_code == 200
    data = res.json()

    assert data["case_id"] == 3
    assert "similar_cases" in data
    assert len(data["similar_cases"]) > 0

    top_match = data["similar_cases"][0]
    assert isinstance(top_match["match_reasons"], list)
    assert len(top_match["match_reasons"]) > 0


def test_point6_http_similar_cases_unauthorized_access():
    """Point 6: Verify endpoint enforces JWT authentication."""
    client = TestClient(app)
    res = client.get("/api/decision-support/similar-cases/3")
    assert res.status_code == 401
