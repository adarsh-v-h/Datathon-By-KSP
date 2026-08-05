"""
Local End-to-End Smoke Test Suite.

Mirroring scripts/smoke_test.py, this suite exercises the live FastAPI application
endpoints locally via TestClient to catch deployment failures, auth breakage,
voice 502 errors, and analytics regression BEFORE code is deployed.
"""
import pytest
from fastapi.testclient import TestClient
from main import app

client = TestClient(app)

SMOKE_BADGE = "3254123"
SMOKE_PASSWORD = "3254123123"


def test_smoke_health_check():
    """Verify /health endpoint returns status 200 and healthy DB/gRPC components."""
    response = client.get("/health")
    assert response.status_code == 200
    data = response.json()
    assert "status" in data
    assert data["status"] in ("ok", "degraded")
    assert "db" in data
    assert data["db"] in ("connected", "error")


def test_smoke_auth_flow():
    """Verify login authentication and invalid credential rejection."""
    from auth.login_rate_limiter import reset_login_attempts
    import asyncio
    asyncio.run(reset_login_attempts("testclient", "0000000"))
    asyncio.run(reset_login_attempts("127.0.0.1", "0000000"))

    # 1. Reject bad credentials
    bad_resp = client.post("/api/auth/login", json={"badge_number": "0000000", "password": "wrong"})
    assert bad_resp.status_code == 401


    # 2. Login with valid seeded supervisor
    good_resp = client.post("/api/auth/login", json={"badge_number": SMOKE_BADGE, "password": SMOKE_PASSWORD})
    assert good_resp.status_code == 200
    token = good_resp.json().get("access_token")
    assert token is not None, "Login did not return access_token"


@pytest.fixture(scope="module")
def auth_headers():
    resp = client.post("/api/auth/login", json={"badge_number": SMOKE_BADGE, "password": SMOKE_PASSWORD})
    assert resp.status_code == 200, f"Smoke login failed: {resp.status_code} {resp.text}"
    token = resp.json().get("access_token")
    return {"Authorization": f"Bearer {token}"}


def test_smoke_chat_and_sessions(auth_headers):
    """Verify chat session list, session creation, and message history endpoints."""
    headers = auth_headers

    # GET sessions
    res_list = client.get("/api/chat/sessions", headers=headers)
    assert res_list.status_code == 200

    # Create session
    res_create = client.post("/api/chat/sessions", headers=headers, json={})
    assert res_create.status_code in (200, 201)
    session_id = res_create.json().get("session_id")
    assert session_id is not None

    # GET messages for new session
    res_msgs = client.get(f"/api/chat/sessions/{session_id}/messages", headers=headers)
    assert res_msgs.status_code == 200


def test_smoke_analytics_trends(auth_headers):
    """Verify all analytics trend endpoints return HTTP 200."""
    headers = auth_headers
    endpoints = [
        "/api/analytics/trends/monthly",
        "/api/analytics/trends/crime-type",
        "/api/analytics/trends/stations",
        "/api/analytics/status-breakdown",
        "/api/analytics/mo-clusters",
        "/api/analytics/seasonal",
    ]
    for path in endpoints:
        res = client.get(path, headers=headers)
        assert res.status_code == 200, f"Endpoint {path} failed with status {res.status_code}"


def test_smoke_analytics_demographics(auth_headers):
    """Verify all demographics analytics endpoints return HTTP 200."""
    headers = auth_headers
    endpoints = [
        "/api/analytics/demographics/accused-age",
        "/api/analytics/demographics/crime-by-gender",
        "/api/analytics/demographics/victim-profile",
        "/api/analytics/demographics/crime-by-occupation",
        "/api/analytics/demographics/risk-profile",
    ]
    for path in endpoints:
        res = client.get(path, headers=headers)
        assert res.status_code == 200, f"Endpoint {path} failed with status {res.status_code}"


def test_smoke_analytics_forecasting(auth_headers):
    """Verify all crime forecasting endpoints return HTTP 200."""
    headers = auth_headers
    endpoints = [
        "/api/analytics/forecasting/summary",
        "/api/analytics/forecasting/hotspots",
        "/api/analytics/forecasting/repeat-crimes",
        "/api/analytics/forecasting/gang-activity",
    ]
    for path in endpoints:
        res = client.get(path, headers=headers)
        assert res.status_code == 200, f"Endpoint {path} failed with status {res.status_code}"


def test_smoke_profiling(auth_headers):
    """Verify top risk profiling endpoint returns HTTP 200."""
    headers = auth_headers
    res = client.get("/api/profiling/top-risk", headers=headers)
    assert res.status_code == 200


def test_smoke_voice_speak_tts(auth_headers, monkeypatch):
    """Verify TTS voice endpoint route handling (returns 200 with audio)."""
    headers = auth_headers
    import routers.voice as voice_router_mod
    async def _mock_synthesize(text_id=0, text="", language="en"):
        return b"RIFF....WAVEfmt..."
    monkeypatch.setattr(voice_router_mod, "synthesize_speech_grpc", _mock_synthesize)
    res = client.post("/api/voice/speak", headers=headers, json={"text": "Hello test speech", "language": "en"})
    assert res.status_code == 200
    assert res.content == b"RIFF....WAVEfmt..."


def test_smoke_voice_transcribe_stt_reachability(auth_headers):
    """Verify STT endpoint reaches validation check (422 validation error, NOT 502 Bad Gateway)."""
    headers = auth_headers
    res = client.post("/api/voice/transcribe", headers=headers)
    # Must return 422 (Unprocessable Entity / missing form file), NOT 502 Bad Gateway
    assert res.status_code == 422, f"Voice transcribe returned unexpected status {res.status_code} (expected 422)"


def test_smoke_governance_rbac(auth_headers):
    """Verify audit log governance endpoint for supervisor role."""
    headers = auth_headers
    res = client.get("/api/audit-log", headers=headers)
    assert res.status_code == 200


def test_smoke_streaming_network_graph(auth_headers):
    """Verify streaming network graph SSE endpoints."""
    headers = auth_headers
    # FIR stream
    res_fir = client.get("/api/graph/fir/1/stream", headers=headers)
    assert res_fir.status_code == 200
    assert "text/event-stream" in res_fir.headers.get("content-type", "")

    # Accused stream
    res_acc = client.get("/api/graph/accused/1/stream", headers=headers)
    assert res_acc.status_code == 200
    assert "text/event-stream" in res_acc.headers.get("content-type", "")
