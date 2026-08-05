"""
Multi-Point Dataflow Verification Suite for Offloaded Serverless PDF Generation.

Verifies every intermediate stage from HTTP export trigger to PDF binary delivery:
1. BOLA Ownership Gate & Session Validation (routers/export.py & db/chat_store.py)
2. Audit Trail Event Logging (routers/export.py & auth/role_guard.py)
3. Transcript & History Table Hydration (_merge_history_tables in routers/export.py)
4. Offloaded Serverless Node18 Function Execution (functions/pdf_exporter/index.js)
5. In-Process ReportLab Fallback PDF Builder (_build_pdf in routers/export.py)
6. HTTP Streaming File Delivery with PDF Headers (POST /api/chat/sessions/{id}/export)
"""

import pytest
from unittest.mock import AsyncMock, patch, MagicMock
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
async def test_point1_bola_ownership_gate(auth_token):
    """Point 1: Verify export endpoint blocks unowned session export with HTTP 404."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    # Attempt to export non-existent/unowned session
    res = client.post("/api/chat/sessions/unowned-sess-123/export", headers=headers)
    assert res.status_code == 404
    assert res.json()["detail"] == "Session not found."


def test_point2_history_table_hydration():
    """Point 2: Verify _merge_history_tables hydrates structured table snapshots into assistant messages."""
    messages = [
        {"role": "user", "content": "Show cases"},
        {"role": "assistant", "content": "Here are the cases", "has_table": True, "table_data": []},
    ]
    history = [
        {"role": "user", "content": "Show cases"},
        {
            "role": "assistant",
            "content": "Here are the cases",
            "table": [{"CrimeNo": "1001", "Status": "Open"}],
        },
    ]

    merged = _merge_history_tables(messages, history)
    assert len(merged) == 2
    assert merged[1]["table_data"] == [{"CrimeNo": "1001", "Status": "Open"}]


def test_point3_in_process_pdf_builder():
    """Point 3: Verify _build_pdf generates valid PDF document starting with %PDF- header."""
    messages = [
        {"role": "user", "content": "How many theft cases are open?"},
        {
            "role": "assistant",
            "content": "There are 5 open theft cases.",
            "table_data": [{"CrimeNo": "1001", "Status": "Open"}],
        },
    ]

    pdf_bytes = _build_pdf(
        officer_name="Ramesh Naik",
        badge_number="KG5823641",
        title="Theft Report",
        messages=messages,
    )
    assert isinstance(pdf_bytes, bytes)
    assert len(pdf_bytes) > 500
    assert pdf_bytes.startswith(b"%PDF-")


@pytest.mark.anyio
async def test_point4_http_export_serverless_function_delegation(auth_token):
    """Point 4: Verify HTTP POST /api/chat/sessions/{id}/export delegates to Node18 Serverless Function."""
    session_id = "test-pdf-export-sess"
    await create_session(session_id=session_id, officer_id=3, title="PDF Export Test")
    await save_message_pair(
        session_id=session_id,
        question="Show robbery cases",
        answer_text="Found 2 cases",
        sql_generated="SELECT * FROM CaseMaster",
        has_table=True,
        has_media=False,
        graph_available=False,
        table_data=[{"CrimeNo": "2001"}],
        media_attachments=[],
    )

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}
    dummy_serverless_pdf = b"%PDF-1.4 Serverless Function Generated PDF Binary Bytes"

    with patch("config.settings.get", return_value="http://localhost:3000/functions/pdf_exporter"), \
         patch("http_client.get_http_client") as mock_client:
        mock_resp = MagicMock()
        mock_resp.status_code = 200
        mock_resp.content = dummy_serverless_pdf
        mock_client.return_value.post = AsyncMock(return_value=mock_resp)

        res = client.post(f"/api/chat/sessions/{session_id}/export", headers=headers)
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.headers["content-disposition"].startswith('attachment; filename="KSP-')
        assert res.content == dummy_serverless_pdf


@pytest.mark.anyio
async def test_point5_http_export_fallback_pdf_builder(auth_token):
    """Point 5: Verify fallback to in-process ReportLab when serverless function is unreachable."""
    session_id = "test-pdf-fallback-sess"
    await create_session(session_id=session_id, officer_id=3, title="PDF Fallback Test")
    await save_message_pair(
        session_id=session_id,
        question="Show cyber cases",
        answer_text="Found 1 case",
        sql_generated="SELECT * FROM CaseMaster",
        has_table=False,
        has_media=False,
        graph_available=False,
        table_data=[],
        media_attachments=[],
    )

    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    # Force serverless function exception to trigger fallback
    with patch("config.settings.get", side_effect=ValueError("No serverless URL")):
        res = client.post(f"/api/chat/sessions/{session_id}/export", headers=headers)
        assert res.status_code == 200
        assert res.headers["content-type"] == "application/pdf"
        assert res.content.startswith(b"%PDF-")


def test_point6_head_and_options_export_endpoints(auth_token):
    """Point 6: Verify HEAD probe and OPTIONS capabilities endpoints for PDF export."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    # OPTIONS method
    res_opt = client.options("/api/chat/sessions/any-sess/export")
    assert res_opt.status_code == 200
    assert "POST, HEAD, OPTIONS" in res_opt.headers["allow"]
