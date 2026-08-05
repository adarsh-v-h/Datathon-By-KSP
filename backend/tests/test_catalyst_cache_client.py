"""
Unit tests for Zoho Catalyst Cache REST client (backend/db/cache_client.py).
"""
import pytest
from unittest.mock import AsyncMock, patch
from db.cache_client import get_value, put_value, delete_value, CacheError


class DummyResponse:
    def __init__(self, status_code: int, json_data: dict = None, text: str = ""):
        self.status_code = status_code
        self._json_data = json_data or {}
        self.text = text

    def json(self):
        return self._json_data


def test_get_value_success(monkeypatch):
    monkeypatch.setenv("CACHE_BASE_URL", "https://api.catalyst.zoho.in/baas/v1/project/100/cache")
    monkeypatch.setenv("CACHE_SEGMENT_ID", "5001")
    monkeypatch.setenv("CATALYST_ORG_ID", "6001")

    async def mock_get(*args, **kwargs):
        return DummyResponse(200, {"data": {"cache_value": "cached_data_xyz"}})

    async def _run():
        with patch("db.cache_client.get_access_token", AsyncMock(return_value="test_token")):
            with patch("db.cache_client.get_http_client") as mock_client_factory:
                mock_client = AsyncMock()
                mock_client.get = mock_get
                mock_client_factory.return_value = mock_client

                val = await get_value("my_key")
                assert val == "cached_data_xyz"

    import asyncio
    asyncio.run(_run())


def test_get_value_not_found(monkeypatch):
    monkeypatch.setenv("CACHE_BASE_URL", "https://api.catalyst.zoho.in/baas/v1/project/100/cache")
    monkeypatch.setenv("CACHE_SEGMENT_ID", "5001")
    monkeypatch.setenv("CATALYST_ORG_ID", "6001")

    async def mock_get(*args, **kwargs):
        return DummyResponse(404, {})

    async def _run():
        with patch("db.cache_client.get_access_token", AsyncMock(return_value="test_token")):
            with patch("db.cache_client.get_http_client") as mock_client_factory:
                mock_client = AsyncMock()
                mock_client.get = mock_get
                mock_client_factory.return_value = mock_client

                val = await get_value("missing_key")
                assert val is None

    import asyncio
    asyncio.run(_run())


def test_put_value_post_success(monkeypatch):
    monkeypatch.setenv("CACHE_BASE_URL", "https://api.catalyst.zoho.in/baas/v1/project/100/cache")
    monkeypatch.setenv("CACHE_SEGMENT_ID", "5001")
    monkeypatch.setenv("CATALYST_ORG_ID", "6001")

    async def mock_post(*args, **kwargs):
        return DummyResponse(200, {"status": "success"})

    async def _run():
        with patch("db.cache_client.get_access_token", AsyncMock(return_value="test_token")):
            with patch("db.cache_client.get_http_client") as mock_client_factory:
                mock_client = AsyncMock()
                mock_client.post = mock_post
                mock_client_factory.return_value = mock_client

                res = await put_value("my_key", "my_val", expiry_in_hours=2)
                assert res is True

    import asyncio
    asyncio.run(_run())


def test_put_value_fallback_to_put(monkeypatch):
    monkeypatch.setenv("CACHE_BASE_URL", "https://api.catalyst.zoho.in/baas/v1/project/100/cache")
    monkeypatch.setenv("CACHE_SEGMENT_ID", "5001")
    monkeypatch.setenv("CATALYST_ORG_ID", "6001")

    async def mock_post(*args, **kwargs):
        return DummyResponse(409, {"status": "conflict"})

    async def mock_put(*args, **kwargs):
        return DummyResponse(200, {"status": "success"})

    async def _run():
        with patch("db.cache_client.get_access_token", AsyncMock(return_value="test_token")):
            with patch("db.cache_client.get_http_client") as mock_client_factory:
                mock_client = AsyncMock()
                mock_client.post = mock_post
                mock_client.put = mock_put
                mock_client_factory.return_value = mock_client

                res = await put_value("my_key", "my_val_updated")
                assert res is True

    import asyncio
    asyncio.run(_run())


def test_delete_value_success(monkeypatch):
    monkeypatch.setenv("CACHE_BASE_URL", "https://api.catalyst.zoho.in/baas/v1/project/100/cache")
    monkeypatch.setenv("CACHE_SEGMENT_ID", "5001")
    monkeypatch.setenv("CATALYST_ORG_ID", "6001")

    async def mock_delete(*args, **kwargs):
        return DummyResponse(200, {"status": "success"})

    async def _run():
        with patch("db.cache_client.get_access_token", AsyncMock(return_value="test_token")):
            with patch("db.cache_client.get_http_client") as mock_client_factory:
                mock_client = AsyncMock()
                mock_client.delete = mock_delete
                mock_client_factory.return_value = mock_client

                res = await delete_value("my_key")
                assert res is True

    import asyncio
    asyncio.run(_run())

