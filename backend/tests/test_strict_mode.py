"""
Unit Tests for STRICT_DEVELOPMENT_MODE & Degraded Mode Observability
Verifies that:
1. In STRICT_DEVELOPMENT_MODE=true, primary path failures re-raise exceptions immediately.
2. In STRICT_DEVELOPMENT_MODE=false, primary path failures emit degraded_mode=True and fallback_reason.
"""

import sys
import os
import pytest
import asyncio
from unittest.mock import patch

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from pipeline.query_pipeline import run_pipeline, PipelineResponse
from pipeline.observability import metrics_collector
from db.knowledge_store import default_knowledge_store


@pytest.mark.anyio
async def test_strict_mode_enabled_raises_exception():
    """In STRICT_DEVELOPMENT_MODE=true, primary path failure must re-raise exception."""
    officer = {"badge_number": "7295834", "role": "policymaker", "unit_id": 14}
    
    with patch("pipeline.query_pipeline.STRICT_DEVELOPMENT_MODE", True):
        with patch.object(default_knowledge_store, "get_document", side_effect=RuntimeError("Primary KnowledgeStore Failure")):
            with pytest.raises(RuntimeError, match="Primary KnowledgeStore Failure"):
                await run_pipeline("Summarize FIR 284", history=[], officer=officer)


@pytest.mark.anyio
async def test_strict_mode_disabled_emits_degraded_flag():
    """In STRICT_DEVELOPMENT_MODE=false, failure sets degraded_mode=True and records metric."""
    officer = {"badge_number": "7295834", "role": "policymaker", "unit_id": 14}

    with patch("pipeline.query_pipeline.STRICT_DEVELOPMENT_MODE", False):
        with patch.object(default_knowledge_store, "get_document", side_effect=RuntimeError("Simulated Store Failure")):
            resp = await run_pipeline("Summarize FIR 284", history=[], officer=officer)
            assert resp is not None
            assert resp.degraded_mode is True
            assert "KnowledgeStore unavailable" in resp.fallback_reason

            summary = metrics_collector.get_summary()
            assert summary["degraded_fallback_count"] > 0
            assert any(f["component"] == "KnowledgeStore" for f in summary["recent_degraded_fallbacks"])
