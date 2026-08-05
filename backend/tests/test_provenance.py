"""
Unit tests for PipelineResponse Provenance & Observability Metrics
"""

import asyncio
from pipeline.query_pipeline import run_pipeline
from db.knowledge_store import default_knowledge_store
from pipeline.indexers import case_indexer
from pipeline.observability import metrics_collector


def test_response_provenance_metadata():
    async def _test():
        # Pre-seed document
        await case_indexer.reindex_case("284")

        # Execute query
        resp = await run_pipeline("Summarize FIR 284", history=[])
        assert resp.error is None
        assert "provenance" in dir(resp) or hasattr(resp, "provenance")
        assert resp.provenance is not None
        assert "documents_used" in resp.provenance
        assert "284" in resp.provenance["documents_used"]
        assert resp.provenance["prompt_version"] == "v1.0"
        assert resp.provenance["confidence_score"] > 0.8

        # Record indexing time metric
        metrics_collector.record_indexing_time(45.2)
        metrics_collector.record_indexing_time(120.5)
        summary = metrics_collector.get_summary()

        assert summary["avg_indexing_delay_ms"] > 0
        assert "p95_indexing_delay_ms" in summary

    asyncio.run(_test())
