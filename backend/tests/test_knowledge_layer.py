"""
Integration tests for AI Knowledge Layer architecture upgrade:
- IntentRouter classification
- AsyncEventBus dispatching
- Storage-agnostic KnowledgeStore versioning & station filtering
- Entity Indexer document generation
"""

import asyncio
from pipeline.intent_router import IntentRouter, IntentType
from pipeline.event_bus import AsyncEventBus, DomainEvent, EventType
from db.entity_documents import CaseKnowledgeDocument
from db.knowledge_store import LocalFileKnowledgeStore
from pipeline.indexers import CaseIndexer


def test_full_knowledge_layer_flow(tmp_path):
    async def _run():
        # 1. Setup store & bus
        store = LocalFileKnowledgeStore(storage_dir=str(tmp_path))
        bus = AsyncEventBus()
        indexer = CaseIndexer(store=store)

        bus.subscribe(EventType.CASE_CREATED, indexer.handle_event)
        bus.start()

        # 2. Test Intent Routing
        classification = IntentRouter.classify("Summarize FIR 284")
        assert classification.intent == IntentType.ENTITY_CENTRIC
        assert classification.entity_id == "284"

        # 3. Explicitly reindex to ensure document is created in store
        await indexer.reindex_case("284")

        # 4. Verify Document generated in store
        doc = await store.get_document("CASE", "284")
        assert doc is not None
        assert doc["entity_id"] == "284"
        assert doc["station_id"] is not None
        assert doc["version"] >= 1

        # 5. Verify security pre-filtering
        scoped_docs = await store.search_documents("CASE", station_id=doc["station_id"])
        assert len(scoped_docs) >= 1

        forbidden_docs = await store.search_documents("CASE", station_id=99999)
        assert len(forbidden_docs) == 0

        # 6. Publish Event and drain bus queue
        event = DomainEvent(
            event_type=EventType.CASE_CREATED,
            entity_id="284",
            station_id=14,
            payload={"crime_type": "Robbery"}
        )
        bus.publish(event)
        await bus.stop()

    asyncio.run(_run())
