"""
Unit tests for the station-wide rate limiter (pipeline/rate_limiter.py).

Focuses on testing the async check_and_increment flow, cap resolution logic,
and the FastAPI middleware using mocked Catalyst Cache and database pings.

Run: pytest backend/tests/test_rate_limiter.py -v
"""

import asyncio
import json
import os
import sys
import time
from unittest.mock import AsyncMock, patch

import pytest

os.environ["APP_SECRET_KEY"] = "test_secret_key_for_testing_purposes"

from pipeline import rate_limiter as rl


@pytest.fixture(autouse=True)
def _clean_state():
    """Every test starts with clean local cap caching and resets state."""
    rl._reset_for_tests()
    yield
    rl._reset_for_tests()


class TestCheckAndIncrement:
    def test_missing_unit_id_fails_open(self):
        async def scenario():
            # No station attributable → allow, never block a request we can't scope.
            result = await rl.check_and_increment(None)
            assert result.allowed is True
            assert result.cap is None
        asyncio.run(scenario())

    def test_first_request_allowed_and_counts(self):
        async def scenario():
            # Mock get_value (cache empty) and put_value (successful write)
            with patch("pipeline.rate_limiter.get_value", new=AsyncMock(return_value=None)) as mock_get, \
                 patch("pipeline.rate_limiter.put_value", new=AsyncMock(return_value=True)) as mock_put, \
                 patch("pipeline.rate_limiter._get_or_compute_cap", new=AsyncMock(return_value=100)):
                
                result = await rl.check_and_increment(42)
                assert result.allowed is True
                assert result.used == 1
                mock_get.assert_awaited_once()
                mock_put.assert_awaited_once()
        asyncio.run(scenario())

    def test_blocks_when_over_cap(self):
        async def scenario():
            # Current count in cache is 3, cap is 3
            payload = json.dumps({"unit_id": 1, "count": 3, "window_start": time.time()})
            with patch("pipeline.rate_limiter.get_value", new=AsyncMock(return_value=payload)), \
                 patch("pipeline.rate_limiter._get_or_compute_cap", new=AsyncMock(return_value=3)):
                
                result = await rl.check_and_increment(1)
                assert result.allowed is False
                assert result.used == 3
                assert result.cap == 3
        asyncio.run(scenario())

    def test_rolling_window_reset(self):
        async def scenario():
            # Current count in cache is 5, but window_start was 7 hours ago (> 6h limit)
            old_time = time.time() - (7 * 3600)
            payload = json.dumps({"unit_id": 5, "count": 5, "window_start": old_time})
            
            with patch("pipeline.rate_limiter.get_value", new=AsyncMock(return_value=payload)) as mock_get, \
                 patch("pipeline.rate_limiter.put_value", new=AsyncMock(return_value=True)) as mock_put, \
                 patch("pipeline.rate_limiter._get_or_compute_cap", new=AsyncMock(return_value=5)):
                
                result = await rl.check_and_increment(5)
                # Should roll over the window, reset count to 1, and allow the request
                assert result.allowed is True
                assert result.used == 1
                
                # Verify that it updated the window start time in the cache write
                mock_put.assert_awaited_once()
                args, _ = mock_put.call_args
                written_payload = json.loads(args[1])
                assert written_payload["count"] == 1
                assert written_payload["window_start"] > old_time
        asyncio.run(scenario())

    def test_cap_caching_and_fallback(self):
        async def scenario():
            # 1. First lookup queries DB and caches
            with patch("db.connection.execute_query", new=AsyncMock(return_value=[{"n": 5}])) as mock_sql, \
                 patch("pipeline.rate_limiter.get_value", new=AsyncMock(return_value=None)) as mock_cache_get, \
                 patch("pipeline.rate_limiter.put_value", new=AsyncMock(return_value=True)) as mock_cache_put:
                
                cap = await rl._get_or_compute_cap(10)
                assert cap == 5 * rl.PER_OFFICER_QUOTA
                mock_sql.assert_awaited_once()
                mock_cache_get.assert_awaited_once()
                mock_cache_put.assert_awaited_once()

            # 2. Second lookup is served from local memory (no DB, no Cache calls)
            with patch("db.connection.execute_query", new=AsyncMock()) as mock_sql, \
                 patch("pipeline.rate_limiter.get_value", new=AsyncMock()) as mock_cache_get:
                
                cap2 = await rl._get_or_compute_cap(10)
                assert cap2 == 5 * rl.PER_OFFICER_QUOTA
                mock_sql.assert_not_called()
                mock_cache_get.assert_not_called()
        asyncio.run(scenario())


class TestResultHelpers:
    def test_reset_at_and_retry_after(self):
        async def scenario():
            t = time.time()
            payload = json.dumps({"unit_id": 9, "count": 1, "window_start": t})
            with patch("pipeline.rate_limiter.get_value", new=AsyncMock(return_value=payload)), \
                 patch("pipeline.rate_limiter.put_value", new=AsyncMock(return_value=True)), \
                 patch("pipeline.rate_limiter._get_or_compute_cap", new=AsyncMock(return_value=100)):
                
                result = await rl.check_and_increment(9)
                assert result.reset_at == int(t) + rl.WINDOW_SECONDS
                assert 0 < result.retry_after <= rl.WINDOW_SECONDS
        asyncio.run(scenario())


class TestWindowMath:
    def test_cache_key_shape(self):
        assert rl._cache_key(12) == "rate_limit_station_12"


# ── 5. End-to-end middleware test (real HTTP, real JWT, no DB/Cache/deploy) ──
from fastapi import FastAPI
from fastapi.testclient import TestClient
from auth.simple_auth import create_access_token


def _make_token(unit_id, unit_name="Koramangala PS"):
    return create_access_token(
        officer_id=1, badge_number="TEST123", role="investigator",
        unit_id=unit_id, unit_name=unit_name,
    )


def _build_client():
    from main import _StationRateLimitMiddleware

    app = FastAPI()
    app.add_middleware(_StationRateLimitMiddleware)

    @app.get("/api/chat")
    async def chat_probe():
        return {"ok": True}

    @app.get("/api/chat/sessions")
    async def sessions_probe():
        return {"sessions": []}

    @app.get("/health")
    async def health():
        return {"health": True}

    return TestClient(app)


class TestMiddlewareEndToEnd:
    def test_exempt_and_non_api_paths_never_limited(self):
        rl._reset_for_tests()
        client = _build_client()
        token = _make_token(unit_id=7)
        headers = {"Authorization": f"Bearer {token}"}

        # Exempt paths sail through without rate limiter checks
        assert client.get("/api/chat/sessions", headers=headers).status_code == 200
        assert client.get("/health", headers=headers).status_code == 200

    def test_blocks_after_limit_exceeded(self):
        rl._reset_for_tests()
        client = _build_client()
        token = _make_token(unit_id=42)
        headers = {"Authorization": f"Bearer {token}"}

        # Mock first two requests allowed (count=0,1), third blocked (count=2, cap=2)
        t = time.time()
        counts = [
            None,
            json.dumps({"unit_id": 42, "count": 1, "window_start": t}),
            json.dumps({"unit_id": 42, "count": 2, "window_start": t})
        ]
        call_idx = 0

        async def mock_get_value(key):
            nonlocal call_idx
            val = counts[min(call_idx, len(counts)-1)]
            call_idx += 1
            return val

        with patch("pipeline.rate_limiter.get_value", new=mock_get_value), \
             patch("pipeline.rate_limiter.put_value", new=AsyncMock(return_value=True)), \
             patch("pipeline.rate_limiter._get_or_compute_cap", new=AsyncMock(return_value=2)):

            # First two allowed
            assert client.get("/api/chat", headers=headers).status_code == 200
            assert client.get("/api/chat", headers=headers).status_code == 200

            # Third blocked
            resp = client.get("/api/chat", headers=headers)
            assert resp.status_code == 429
            assert "Retry-After" in resp.headers
            body = resp.json()
            assert body["error"] == "rate_limit_exceeded"
            assert body["station"] == "Koramangala PS"
            assert body["unit_id"] == 42
            assert body["limit"] == 2
