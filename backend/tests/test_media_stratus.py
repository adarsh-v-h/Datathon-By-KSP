"""
Unit tests for Stratus Object Storage evidence media resolution and download router.
"""

import asyncio
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient

from pipeline.media_resolver import collect_case_master_ids, build_stratus_urls, resolve_media
from main import app
from auth.simple_auth import create_access_token


class TestMediaStratus:
    def test_collect_case_master_ids(self):
        results = [
            {"CaseMasterID": 101, "CrimeNo": "FIR-101"},
            {"case_master_id": "102"},
            {"CaseMasterID": 101},  # duplicate
            {"other": "data"},
        ]
        assert collect_case_master_ids(results) == [101, 102]

    def test_build_stratus_urls(self):
        preview, download = build_stratus_urls("ev_101_cctv.mp4", "cctv.mp4", "video")
        assert "sample" in preview or "/api/media/preview/ev_101_cctv.mp4" in preview
        assert "zohostratus.in" not in preview  # Never expose raw Stratus bucket URL to client
        assert "/api/media/download/ev_101_cctv.mp4?filename=cctv.mp4" in download

    def test_resolve_media_empty(self):
        assert asyncio.run(resolve_media([])) == []
        assert asyncio.run(resolve_media([{"other": "data"}])) == []

    def test_resolve_media_queries_evidence_rows(self, monkeypatch):
        async def fake_execute(sql, params):
            assert 108 in params
            return [
                {
                    "media_id": 42,
                    "case_master_id": 108,
                    "media_type": "video",
                    "file_name": "cctv_koramangala.mp4",
                    "stratus_folder_id": "evidence",
                    "stratus_file_id": "ev_108_cctv.mp4",
                    "description": "CCTV camera clip",
                },
                {
                    "media_id": 43,
                    "case_master_id": 108,
                    "media_type": "document",
                    "file_name": "forensic_analysis.txt",
                    "stratus_folder_id": "evidence",
                    "stratus_file_id": "ev_108_forensic.txt",
                    "description": "Forensic lab note",
                },
            ]

        monkeypatch.setattr("pipeline.media_resolver.execute_query", fake_execute)

        items = asyncio.run(resolve_media([{"CaseMasterID": 108}]))
        assert len(items) == 2
        assert items[0]["media_id"] == 42
        assert items[0]["media_type"] == "video"
        assert items[0]["file_name"] == "cctv_koramangala.mp4"
        assert "/api/media/download/ev_108_cctv.mp4" in items[0]["download_url"]

        assert items[1]["media_type"] == "document"
        assert "forensic_analysis.txt" in items[1]["file_name"]

    def test_download_endpoint_requires_auth(self):
        client = TestClient(app)
        resp = client.get("/api/media/download/ev_108_cctv.mp4")
        assert resp.status_code == 401

    def test_preview_endpoint_requires_auth(self):
        client = TestClient(app)
        resp = client.get("/api/media/preview/ev_108_cctv.mp4")
        assert resp.status_code == 401

    def test_download_endpoint_returns_attachment_header(self):
        client = TestClient(app)
        token = create_access_token(1001, "KGID-1001", "investigator", unit_id=1, unit_name="Koramangala PS")
        headers = {"Authorization": f"Bearer {token}"}

        resp = client.get("/api/media/download/ev_108_cctv.mp4?filename=cctv_clip.mp4", headers=headers)
        assert resp.status_code == 200
        assert "Content-Disposition" in resp.headers
        assert 'attachment; filename="cctv_clip.mp4"' in resp.headers["Content-Disposition"]

    def test_station_scope_enforcement_blocks_other_stations(self, monkeypatch):
        async def fake_execute(sql, params):
            # Simulate evidence file belonging to UnitID = 99 (Indiranagar PS)
            return [{"media_id": 1, "UnitID": 99}]

        monkeypatch.setattr("routers.media.execute_query", fake_execute)

        client = TestClient(app)
        # Officer belongs to UnitID = 1 (Koramangala PS)
        token = create_access_token(1001, "KGID-1001", "investigator", unit_id=1, unit_name="Koramangala PS")
        headers = {"Authorization": f"Bearer {token}"}

        resp = client.get("/api/media/preview/ev_99_secret.mp4", headers=headers)
        assert resp.status_code == 403
        assert "only permitted to access evidence media belonging to your station" in resp.json()["detail"]
