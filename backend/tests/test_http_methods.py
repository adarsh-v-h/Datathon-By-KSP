"""
Tests for expanded REST HTTP Methods (QUERY, PATCH, HEAD, DELETE, OPTIONS, PURGE).
"""

from fastapi.testclient import TestClient
from main import app
from auth.simple_auth import create_access_token
from db.chat_store import create_session as create_chat_session_row
import asyncio

client = TestClient(app)


def get_auth_headers():
    token = create_access_token(officer_id=1, badge_number="3254123", role="investigator")
    return {"Authorization": f"Bearer {token}"}


def test_head_health():
    res = client.head("/health")
    assert res.status_code == 200
    assert "x-health-status" in res.headers
    assert len(res.content) == 0


def test_query_chat():
    headers = get_auth_headers()
    payload = {"question": "How many open cases?", "history_limit": 5}
    res = client.request("QUERY", "/api/chat/query", json=payload, headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "answer_text" in data
    assert "table_data" in data


def test_patch_and_delete_session():
    session_id = "test-http-methods-sess-1"
    asyncio.run(create_chat_session_row(session_id, officer_id=1, title="Initial Title"))
    headers = get_auth_headers()

    # Test PATCH (Rename session)
    patch_res = client.patch(
        f"/api/chat/sessions/{session_id}",
        json={"title": "Updated HTTP Method Title"},
        headers=headers,
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["status"] == "success"

    # Verify updated title in session list
    list_res = client.get("/api/chat/sessions", headers=headers)
    assert list_res.status_code == 200
    sessions = list_res.json()["sessions"]
    matched = [s for s in sessions if s["session_id"] == session_id]
    if matched:
        assert matched[0]["title"] == "Updated HTTP Method Title"

    # Test OPTIONS
    options_res = client.options(f"/api/chat/sessions/{session_id}")
    assert options_res.status_code == 200
    assert "allow" in options_res.headers
    assert "PATCH" in options_res.headers["allow"]
    assert "DELETE" in options_res.headers["allow"]

    # Test DELETE (Soft delete)
    del_res = client.delete(f"/api/chat/sessions/{session_id}", headers=headers)
    assert del_res.status_code == 200
    assert del_res.json()["status"] == "success"


def test_head_session_messages():
    session_id = "test-http-methods-sess-2"
    asyncio.run(create_chat_session_row(session_id, officer_id=1, title="Head Test Session"))
    headers = get_auth_headers()

    res = client.head(f"/api/chat/sessions/{session_id}/messages", headers=headers)
    assert res.status_code == 200
    assert "x-total-count" in res.headers
    assert len(res.content) == 0


def test_head_and_options_media():
    headers = get_auth_headers()
    head_res = client.head("/api/media/preview/stratus-12345", headers=headers)
    assert head_res.status_code == 200
    assert "content-type" in head_res.headers
    assert len(head_res.content) == 0

    options_res = client.options("/api/media/preview/stratus-12345")
    assert options_res.status_code == 200
    assert "allow" in options_res.headers


def test_purge_analytics_cache():
    res = client.request("PURGE", "/internal/analytics/cache")
    assert res.status_code == 200
    assert res.json()["status"] == "success"
