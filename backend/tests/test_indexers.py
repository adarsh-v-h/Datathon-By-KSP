"""
Unit tests for backend/pipeline/indexers.py
"""

import asyncio
from pipeline.indexers import CaseIndexer, AccusedIndexer
from db.knowledge_store import LocalFileKnowledgeStore


def test_case_indexer_reindex(tmp_path):
    async def _test():
        store = LocalFileKnowledgeStore(storage_dir=str(tmp_path))
        indexer = CaseIndexer(store=store)

        doc = await indexer.reindex_case("284")
        assert doc is not None
        assert doc.entity_id == "284"
        assert doc.version == 1

        fetched = await store.get_document("CASE", "284")
        assert fetched is not None
        assert fetched["entity_id"] == "284"
        assert fetched["version"] == 1
        assert "station_id" in fetched

        # Test version increment on re-indexing
        doc2 = await indexer.reindex_case("284")
        assert doc2 is not None

        fetched2 = await store.get_document("CASE", "284")
        assert fetched2["version"] == 2

    asyncio.run(_test())
