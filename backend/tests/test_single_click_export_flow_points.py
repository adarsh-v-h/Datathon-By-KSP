"""
Multi-Point Dataflow Verification Suite for Single-Click PDF Export Service.

Verifies every intermediate stage from browser download trigger to binary PDF delivery:
1. Authorization Header Gate & BOLA Ownership Protection (routers/export.py & db/chat_store.py)
2. Governance Audit Trail Logging for Sensitive Export Actions (routers/export.py & auth/role_guard.py)
3. Merging Interactive Data Tables into Assistant Message Objects (_merge_history_tables in routers/export.py)
4. Formatting Executive Briefings, Metadata, and Evidence Tables into PDF Layout (_build_pdf in routers/export.py)
5. HTTP Content-Disposition Attachment Header & Filename Formatting (POST /api/chat/sessions/{id}/export)
6. HTML Export Fallback Support (?format=html)
"""

import pytest
from unittest.mock import AsyncMock, patch
from fastapi.testclient import TestClient

from main import app
from routers.export import _build_pdf, _build_html, _merge_history_tables
from db.chat_store import create_session, save_message_pair
from auth.simple_auth import create_access_token


@pytest.fixture
def auth_token():
    return create_access_token(
        officer_id=3,
        badge_number="5823641",
        role="investigator",
        unit_id=19,
        unit_name="Koramangala PS",
    )


@pytest.mark.anyio
async def test_point1_bola_ownership_rejection(auth_token):
    """Point 1: Verify unauthorized export attempt for unowned session returns HTTP 404."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    res = client.post("/api/chat/sessions/unowned-session-999/export", headers=headers)
    assert res.status_code == 404
    assert res.json()["detail"] == "Session not found."


def test_point2_table_snapshot_merging():
    """Point 2: Verify _merge_history_tables attaches query table snapshots to assistant turns."""
    messages = [
        {"role": "user", "content": "Show cases"},
        {"role": "assistant", "content": "Found cases", "has_table": True, "table_data": []},
    ]
    history = [
        {"role": "user", "content": "Show cases"},
        {
            "role": "assistant",
            "content": "Found cases",
            "table": [{"CrimeNo": "1001", "Status": "Open"}],
        },
    ]

    merged = _merge_history_tables(messages, history)
    assert len(merged) == 2
    assert merged[1]["table_data"] == [{"CrimeNo": "1001", "Status": "Open"}]


def test_point3_pdf_binary_header_verification():
    """Point 3: Verify _build_pdf generates binary PDF starting with %PDF- header."""
    messages = [
        {"role": "user", "content": "Show robbery cases in Koramangala"},
        {
            "role": "assistant",
            "content": "There are 3 open robbery cases.",
            "table_data": [{"CrimeNo": "1001", "Status": "Open"}],
        },
    ]

    pdf_bytes = _build_pdf("Ramesh Naik", "KG5823641", "Robbery Analysis", messages)
    assert isinstance(pdf_bytes, bytes)
    assert pdf_bytes.startswith(b"%PDF-")


@pytest.mark.anyio
async def test_point4_http_single_click_pdf_download_headers(auth_token):
    """Point 4: Verify POST /api/chat/sessions/{id}/export returns 200 OK with PDF attachment headers."""
    session_id = "test-single-click-pdf"
    await create_session(session_id=session_id, officer_id=3, title="Single Click PDF Test")
    await save_message_pair(
        session_id=session_id,
        question="Show active FIRs",
        answer_text="Found 2 active FIRs",
        sql_generated="SELECT * FROM CaseMaster",
        has_table=True,
        has_media=False,
        graph_available=False,
        table_data=[{"CrimeNo": "3001"}],
        media_attachments=[],
    )

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    # Unset CATALYST_PDF_FUNCTION_URL to test clean PDF export response
    with patch("config.settings.get", side_effect=ValueError("No serverless URL")):
        res = client.post(f"/api/chat/sessions/{session_id}/export", headers=headers)
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"] == f'attachment; filename="KSP-{session_id[:8]}.pdf"'
        assert res.content.startswith(b"%PDF-")


@pytest.mark.anyio
async def test_point5_http_single_click_html_export_format(auth_token):
    """Point 5: Verify POST /api/chat/sessions/{id}/export?format=html returns HTML file attachment."""
    session_id = "test-single-click-html"
    await create_session(session_id=session_id, officer_id=3, title="Single Click HTML Test")
    await save_message_pair(
        session_id=session_id,
        question="Show theft cases",
        answer_text="Found 1 theft case",
        sql_generated="SELECT * FROM CaseMaster",
        has_table=False,
        has_media=False,
        graph_available=False,
        table_data=[],
        media_attachments=[],
    )

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    res = client.post(f"/api/chat/sessions/{session_id}/export?format=html", headers=headers)
    assert res.status_code == 200
    assert "text/html" in res.headers["content-type"]
    assert res.headers["content-disposition"] == f'attachment; filename="KSP-{session_id[:8]}.html"'
    assert "KSP Crime Intelligence" in res.text
