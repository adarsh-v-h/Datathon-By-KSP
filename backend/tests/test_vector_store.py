"""
Unit tests for backend/db/vector_store.py
"""

import asyncio
from db.knowledge_store import LocalFileKnowledgeStore
from db.entity_documents import CaseKnowledgeDocument
from db.vector_store import LocalVectorStore


def test_vector_store_search(tmp_path):
    async def _test():
        store = LocalFileKnowledgeStore(storage_dir=str(tmp_path))
        vector_store = LocalVectorStore(knowledge_store=store)

        doc1 = CaseKnowledgeDocument(
            entity_id="CASE101",
            station_id=14,
            summary_text="Cyber fraud fake OTP scam.",
            curated_embedding_text="FIR: 101 | Category: Cyber Crime | Modus Operandi: Cyber fraud involving fake OTP calls to bank customers."
        )
        doc2 = CaseKnowledgeDocument(
            entity_id="CASE102",
            station_id=14,
            summary_text="Armed robbery at jewelry shop near bus stop.",
            curated_embedding_text="FIR: 102 | Category: Robbery | Modus Operandi: Armed robbery at jewelry shop near bus stop."
        )
        doc3 = CaseKnowledgeDocument(
            entity_id="CASE103",
            station_id=99,
            summary_text="Another cyber fraud fake OTP case.",
            curated_embedding_text="FIR: 103 | Category: Cyber Crime | Modus Operandi: Cyber fraud fake OTP scam."
        )

        await store.save_document(doc1)
        await store.save_document(doc2)
        await store.save_document(doc3)

        # Search for cyber fraud in station 14
        results = await vector_store.search_similar_cases("cyber fraud fake OTP", station_id=14)
        assert len(results) == 1
        assert results[0]["document"]["entity_id"] == "CASE101"
        assert results[0]["score"] > 0.3

        # Search for robbery
        robbery_res = await vector_store.search_similar_cases("robbery jewelry shop bus stop", station_id=14)
        assert len(robbery_res) == 1
        assert robbery_res[0]["document"]["entity_id"] == "CASE102"

    asyncio.run(_test())
