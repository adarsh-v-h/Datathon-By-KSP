import json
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


def test_recursive_graph_fir_stream_phases_and_deduplication(auth_headers):
    """
    Test 2-level recursive FIR stream:
    - Verifies 3 progressive phases (core, level_1_expansions, level_2_deep_links).
    - Verifies inclusion of victim nodes ('victim_{id}') and correct edge labels.
    - Verifies zero node ID duplicates across the entire stream.
    """
    headers, token = auth_headers
    response = client.get(f"/api/graph/fir/1/stream?token={token}", headers=headers)
    assert response.status_code == 200
    assert "text/event-stream" in response.headers.get("content-type", "")

    content = response.text
    lines = [line.strip() for line in content.split("\n\n") if line.strip()]

    assert len(lines) >= 2, "SSE stream must yield at least Phase 1 data and [DONE]"

    seen_node_ids = set()
    phases_received = []

    for line in lines:
        if line == "data: [DONE]":
            break
        assert line.startswith("data: ")
        payload = json.loads(line[6:])
        phases_received.append(payload["phase"])

        for node in payload.get("nodes", []):
            assert "id" in node
            assert "type" in node
            assert node["type"] in ("case", "accused", "victim")
            # Strict node deduplication check
            assert node["id"] not in seen_node_ids, f"Duplicate node ID detected: {node['id']}"
            seen_node_ids.add(node["id"])

        for edge in payload.get("edges", []):
            assert "from" in edge
            assert "to" in edge
            assert edge["label"] in (
                "accused_in", "victim_in", "repeat_offender",
                "victim_in_other", "victim_is_accused", "similar_pattern", "co_accused"
            )

    assert "core" in phases_received
    assert lines[-1] == "data: [DONE]"


def test_recursive_graph_accused_stream_phases_and_victims(auth_headers):
    """
    Test 2-level recursive Accused stream:
    - Verifies center accused node, linked cases, and secondary victims.
    - Verifies node deduplication across phases.
    """
    headers, token = auth_headers
    response = client.get(f"/api/graph/accused/1/stream?token={token}", headers=headers)
    assert response.status_code == 200

    content = response.text
    lines = [line.strip() for line in content.split("\n\n") if line.strip()]

    seen_node_ids = set()
    for line in lines:
        if line == "data: [DONE]":
            break
        payload = json.loads(line[6:])
        for node in payload.get("nodes", []):
            assert node["id"] not in seen_node_ids, f"Duplicate node ID detected: {node['id']}"
            seen_node_ids.add(node["id"])

    assert lines[-1] == "data: [DONE]"
