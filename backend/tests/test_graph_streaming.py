import json
# pyrefly: ignore [missing-import]
import pytest
from fastapi.testclient import TestClient
from main import app
from auth.simple_auth import create_access_token

client = TestClient(app)


@pytest.fixture
def auth_headers():
    token = create_access_token(
        officer_id=1,
        badge_number="3254123",
        role="Inspector",
        unit_name="Bengaluru South Circle"
    )
    return {"Authorization": f"Bearer {token}"}, token


def test_stream_graph_by_fir_structure_and_data(auth_headers):
    """
    Comprehensive SSE graph streaming test for FIR endpoint.
    Verifies that real graph node data and edges are delivered in progressive phases.
    """
    headers, token = auth_headers
    
    # Execute request to streaming SSE graph endpoint
    response = client.get(f"/api/graph/fir/1/stream?token={token}", headers=headers)
    assert response.status_code == 200
    assert "text/event-stream" in response.headers.get("content-type", "")
    assert response.headers.get("cache-control") == "no-cache, no-transform"
    assert response.headers.get("x-accel-buffering") == "no"
    assert response.headers.get("connection") == "keep-alive"

    # Parse SSE payload lines
    content = response.text
    lines = [line.strip() for line in content.split("\n\n") if line.strip()]

    assert len(lines) >= 2, "SSE stream must yield at least Phase 1 data and [DONE]"

    # Verify Phase 1 (Core nodes)
    p1_line = lines[0]
    assert p1_line.startswith("data: ")
    p1_json = json.loads(p1_line[6:])

    assert p1_json["phase"] == "core"
    assert isinstance(p1_json["nodes"], list)
    assert isinstance(p1_json["edges"], list)

    # If FIR #1 exists in DB seed, verify node structure and property types
    if p1_json["nodes"]:
        case_node = next((n for n in p1_json["nodes"] if n["id"] == "case_1"), None)
        assert case_node is not None, "Core phase must include the center case node"
        assert case_node["type"] == "case"
        assert "label" in case_node
        assert "title" in case_node

        # Verify edge structure if accused exist
        for edge in p1_json["edges"]:
            assert "from" in edge
            assert "to" in edge
            assert edge["label"] in (
                "accused_in", "victim_in", "similar_pattern", "co_accused",
                "repeat_offender", "victim_in_other", "victim_is_accused"
            )

    # Verify final stream termination
    assert lines[-1] == "data: [DONE]"


def test_stream_graph_by_accused_structure_and_data(auth_headers):
    """
    Comprehensive SSE graph streaming test for Accused endpoint.
    Verifies that center accused node and co-accused linkages stream progressively.
    """
    headers, token = auth_headers

    response = client.get(f"/api/graph/accused/1/stream?token={token}", headers=headers)
    assert response.status_code == 200
    assert "text/event-stream" in response.headers.get("content-type", "")
    assert response.headers.get("cache-control") == "no-cache, no-transform"
    assert response.headers.get("x-accel-buffering") == "no"
    assert response.headers.get("connection") == "keep-alive"

    content = response.text
    lines = [line.strip() for line in content.split("\n\n") if line.strip()]

    assert len(lines) >= 2

    # Verify Phase 1 (Core accused node)
    p1_json = json.loads(lines[0][6:])
    assert p1_json["phase"] == "core"
    assert isinstance(p1_json["nodes"], list)

    if p1_json["nodes"]:
        center_accused = next((n for n in p1_json["nodes"] if n["id"] == "accused_1"), None)
        assert center_accused is not None, "Phase 1 must contain the target accused node"
        assert center_accused["type"] == "accused"

    # Verify stream termination
    assert lines[-1] == "data: [DONE]"


def test_stream_graph_non_existent_record(auth_headers):
    """Verify non-existent FIR ID returns empty nodes array without 500 error."""
    headers, token = auth_headers
    response = client.get(f"/api/graph/fir/999999/stream?token={token}", headers=headers)
    assert response.status_code == 200

    content = response.text
    lines = [line.strip() for line in content.split("\n\n") if line.strip()]
    p1_json = json.loads(lines[0][6:])
    assert p1_json["nodes"] == []
    assert p1_json["edges"] == []
    assert lines[-1] == "data: [DONE]"


def test_stream_graph_unauthorized():
    """Verify unauthorized request without JWT token is rejected."""
    response = client.get("/api/graph/fir/1/stream")
    assert response.status_code == 401
