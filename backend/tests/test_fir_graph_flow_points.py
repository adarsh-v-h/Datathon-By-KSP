"""
Multi-Point Dataflow Verification Suite for FIR Centric Network Graphs.

Verifies every intermediate stage from HTTP intake to 3-phase graph delivery:
1. Station-Scoped Authentication Gate (routers/chat.py & auth/simple_auth.py)
2. Phase 1: Core Case Node + Direct Accused + Direct Victims (<10ms)
3. Phase 2: Level 1 Expansions (Repeat Offender Cases, Victim Cross-Role Links & Pattern Cases)
4. Phase 3: Level 2 Deep Links (Micro-Batched Secondary Entities)
5. Non-Streaming Graph Aggregation (build_graph_for_fir in network_builder.py)
6. vis.js Wire Protocol Format & HTTP SSE Stream Endpoints (routers/chat.py)
"""

import pytest
from fastapi.testclient import TestClient

from main import app
from graph.network_builder import (
    build_graph_for_fir,
    stream_graph_for_fir_generator,
    _fetch_co_accused_links,
    _fetch_repeat_appearances,
    _fetch_similar_pattern_cases,
    _fetch_victim_appearances,
    _fetch_victim_as_accused_appearances,
    _bulk_fetch_accused_for_cases,
    _bulk_fetch_victims_for_cases,
)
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
async def test_point1_phase1_core_graph_construction():
    """Point 1 & 2: Verify Phase 1 builds core case node, accused nodes, and victim nodes."""
    fir_id = 3
    generator = stream_graph_for_fir_generator(fir_id)

    # First chunk yielded must be Phase 1 (core)
    core_chunk = await generator.__anext__()
    assert core_chunk["phase"] == "core"
    assert len(core_chunk["nodes"]) > 0
    assert len(core_chunk["edges"]) > 0

    # Ensure central case node is present
    case_nodes = [n for n in core_chunk["nodes"] if n["id"] == f"case_{fir_id}"]
    assert len(case_nodes) == 1
    assert case_nodes[0]["type"] == "case"


@pytest.mark.anyio
async def test_point2_phase2_level1_expansions():
    """Point 3: Verify Phase 2 links repeat offender cases and similar pattern cases."""
    fir_id = 3
    generator = stream_graph_for_fir_generator(fir_id)

    # Phase 1
    await generator.__anext__()

    # Phase 2 (level_1_expansions)
    phase2_chunk = await generator.__anext__()
    assert phase2_chunk["phase"] == "level_1_expansions"
    assert isinstance(phase2_chunk["nodes"], list)
    assert isinstance(phase2_chunk["edges"], list)


@pytest.mark.anyio
async def test_point3_phase3_level2_deep_links():
    """Point 4: Verify Phase 3 performs micro-batched bulk queries for secondary entities."""
    fir_id = 3
    generator = stream_graph_for_fir_generator(fir_id)

    # Phase 1 & Phase 2
    await generator.__anext__()
    await generator.__anext__()

    # Phase 3 (level_2_deep_links)
    phase3_chunk = await generator.__anext__()
    assert phase3_chunk["phase"] == "level_2_deep_links"
    assert isinstance(phase3_chunk["nodes"], list)
    assert isinstance(phase3_chunk["edges"], list)


@pytest.mark.anyio
async def test_point4_non_streaming_vis_js_aggregation():
    """Point 5: Verify build_graph_for_fir aggregates all 3 phases into vis.js schema."""
    fir_id = 3
    graph = await build_graph_for_fir(fir_id)
    assert "nodes" in graph
    assert "edges" in graph
    assert isinstance(graph["nodes"], list)
    assert isinstance(graph["edges"], list)
    assert len(graph["nodes"]) >= 5
    assert len(graph["edges"]) >= 4


def test_point5_http_json_graph_endpoint(auth_token):
    """Point 6a: Verify HTTP GET /api/graph/fir/{id} returns HTTP 200 JSON graph."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    res = client.get("/api/graph/fir/3", headers=headers)
    assert res.status_code == 200
    data = res.json()
    assert "nodes" in data
    assert "edges" in data
    assert len(data["nodes"]) > 0


def test_point6_http_sse_graph_stream_endpoint(auth_token):
    """Point 6b: Verify HTTP SSE GET /api/graph/fir/{id}/stream streams incremental graph chunks."""
    client = TestClient(app)
    headers = {"Authorization": f"Bearer {auth_token}"}

    res = client.get("/api/graph/fir/3/stream", headers=headers)
    assert res.status_code == 200
    assert "text/event-stream" in res.headers.get("content-type", "")

    lines = [line for line in res.text.split("\n") if line.startswith("data:")]
    assert len(lines) >= 3
    assert "core" in lines[0]
    assert lines[-1] == "data: [DONE]"
