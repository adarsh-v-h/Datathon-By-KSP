"""
Explicit multi-point flow test suite for 100% NoSQL Chat Session & Message Retrieval.

Verifies every middle point in the end-to-end flow:
1. Direct NoSQL session & transcript functions (nosql_client.py, session_store.py)
2. Backend chat_store 100% NoSQL resolution functions (chat_store.py)
3. Router HTTP API endpoints & payloads matching Frontend contracts (routers/chat.py)
"""

import pytest
import asyncio
from fastapi.testclient import TestClient

from main import app
from db.chat_store import (
    get_sessions_for_officer,
    get_session_owner,
    verify_session_owner,
    get_messages_for_session,
    save_message_pair,
    create_session,
)
from conversation.session_store import get_session, list_sessions
from conversation.history import get_history, save_turn
from auth.simple_auth import create_access_token


@pytest.fixture
def test_officer_token():
    # Officer 3: Ramesh Naik (Unit 19)
    return create_access_token(
        officer_id=3,
        badge_number="5823641",
        role="investigator",
        unit_id=19,
        unit_name="Koramangala PS",
    )


@pytest.mark.anyio
async def test_point1_direct_nosql_session_and_history_store():
    """Point 1: Verify direct NoSQL session_store & history store read/write."""
    session_id = "test-nosql-sess-p1"
    
    # Create session in NoSQL
    stored = await create_session(session_id=session_id, officer_id=3, title="Test NoSQL Session")
    assert stored is True

    # Retrieve session from NoSQL
    owner_id = await get_session_owner(session_id)
    assert owner_id == 3

    # Save turn in NoSQL
    await save_turn(session_id, "Hello NoSQL prompt", "Hello NoSQL answer")

    # Get history from NoSQL
    history = await get_history(session_id)
    assert len(history) >= 2
    assert history[0]["role"] == "user"
    assert history[0]["content"] == "Hello NoSQL prompt"
    assert history[1]["role"] == "assistant"
    assert history[1]["content"] == "Hello NoSQL answer"


@pytest.mark.anyio
async def test_point2_chat_store_nosql_resolution():
    """Point 2: Verify chat_store 100% NoSQL resolution without MySQL fallback."""
    session_id = "test-nosql-sess-p2"
    await create_session(session_id=session_id, officer_id=3, title="NoSQL Flow Verification")
    await save_message_pair(
        session_id=session_id,
        question="How many robbery cases are active?",
        answer_text="There are 4 active robbery cases.",
        sql_generated="SELECT COUNT(*) FROM CaseMaster WHERE CaseStatusID = 1",
        has_table=True,
        has_media=False,
        graph_available=True,
        table_data=[{"count": 4}],
        media_attachments=[],
    )

    # Test session list
    sessions = await get_sessions_for_officer(3, limit=10)
    assert isinstance(sessions, list)
    assert len(sessions) > 0

    # Ensure titles are cleaned and not empty
    first_sess = sessions[0]
    assert "session_id" in first_sess
    assert "title" in first_sess
    assert first_sess["title"] != ""
    assert first_sess["title"] != "None"

    # Verify session ownership logic via NoSQL
    is_owned = await verify_session_owner(session_id, 3)
    assert is_owned is True

    # Verify foreign ownership returns False
    is_foreign_owned = await verify_session_owner(session_id, 9999)
    assert is_foreign_owned is False

    # Verify get_messages_for_session returns structured NoSQL transcript list
    messages = await get_messages_for_session(session_id)
    assert isinstance(messages, list)
    assert len(messages) >= 2
    assert messages[0]["role"] == "user"
    assert messages[0]["content"] == "How many robbery cases are active?"
    assert messages[1]["role"] == "assistant"
    assert messages[1]["content"] == "There are 4 active robbery cases."


def test_point3_router_http_endpoints(test_officer_token):
    """Point 3: Verify FastAPI HTTP endpoints return expected JSON schema from NoSQL for Frontend."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {test_officer_token}"}

    # 1. POST /api/chat/sessions (Create new session in NoSQL)
    res_create = client.post("/api/chat/sessions", headers=headers)
    assert res_create.status_code == 201
    new_sess = res_create.json()
    assert "session_id" in new_sess
    assert new_sess["title"] == "New chat"
    target_sid = new_sess["session_id"]

    # 2. GET /api/chat/sessions (List NoSQL sessions)
    res_sess = client.get("/api/chat/sessions", headers=headers)
    assert res_sess.status_code == 200
    data = res_sess.json()
    assert "sessions" in data
    sessions = data["sessions"]
    assert len(sessions) > 0
    assert any(s["session_id"] == target_sid for s in sessions)

    # 3. GET /api/chat/sessions/{id}/messages (Get NoSQL messages)
    res_msgs = client.get(f"/api/chat/sessions/{target_sid}/messages", headers=headers)
    assert res_msgs.status_code == 200
    msg_data = res_msgs.json()
    assert "messages" in msg_data
    assert isinstance(msg_data["messages"], list)
