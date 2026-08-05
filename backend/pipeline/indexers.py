"""
Entity Indexer Modules
Subscribes to domain events from AsyncEventBus and regenerates entity knowledge documents
in the KnowledgeStore.
"""

import sys
import os
import asyncio

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from db.connection import execute_query
from db.entity_documents import (
    CaseKnowledgeDocument,
    AccusedKnowledgeDocument,
    OfficerKnowledgeDocument,
    StationKnowledgeDocument,
)
from db.knowledge_store import default_knowledge_store, BaseKnowledgeStore
from db.embedding_cache import embedding_cache
from pipeline.event_bus import global_event_bus, DomainEvent, EventType


class CaseIndexer:
    """Indexes single case entity knowledge documents."""

    def __init__(self, store: BaseKnowledgeStore = default_knowledge_store):
        self.store = store

    async def reindex_case(self, case_id: str) -> CaseKnowledgeDocument | None:
        """Hydrate case document from MySQL and save to store."""
        # Query CaseMaster with joins for station, status, subhead
        query = """
            SELECT cm.CaseMasterID, cm.CrimeNo, cm.CrimeRegisteredDate, cm.BriefFacts,
                   cm.PoliceStationID, csh.CrimeHeadName, csm.CaseStatusName, u.UnitName, u.DistrictID
            FROM CaseMaster cm
            LEFT JOIN CrimeSubHead csh ON csh.CrimeSubHeadID = cm.CrimeMinorHeadID
            LEFT JOIN CaseStatusMaster csm ON csm.CaseStatusID = cm.CaseStatusID
            LEFT JOIN Unit u ON u.UnitID = cm.PoliceStationID
            WHERE cm.CrimeNo = %s OR cm.CaseMasterID = %s
            LIMIT 1
        """
        rows = []
        try:
            rows = await execute_query(query, (case_id, case_id if case_id.isdigit() else -1))
        except Exception as e:
            print(f"[CaseIndexer] Error querying MySQL for case {case_id}: {e}", file=sys.stderr)

        if not rows:
            # Fallback placeholder if DB lookup fails or is unseeded
            doc = CaseKnowledgeDocument(
                entity_id=str(case_id),
                fir_number=str(case_id),
                crime_type="Investigation",
                crime_stage="Pending",
                registration_date="2024-01-01",
                station_id=14,
                summary_text=f"FIR #{case_id} criminal investigation case document.",
            )
            await self.store.save_document(doc)
            return doc

        r = rows[0]
        case_master_id = r.get("CaseMasterID")
        station_id = r.get("PoliceStationID") or 14
        district_id = r.get("DistrictID")

        # Fetch accused details
        accused_rows = []
        try:
            accused_rows = await execute_query("SELECT AccusedName, AgeYear FROM Accused WHERE CaseMasterID = %s", (case_master_id,))
        except Exception:
            pass

        # Construct summary prose
        fir_no = r.get("CrimeNo", str(case_id))
        facts = r.get("BriefFacts", "No details available.")
        crime_head = r.get("CrimeHeadName", "General Offense")
        status = r.get("CaseStatusName", "Under Investigation")
        station = r.get("UnitName", "Local Police Station")
        accused_str = ", ".join([a.get("AccusedName") or "Unknown" for a in accused_rows]) or "None identified"

        summary = (
            f"FIR {fir_no} registered at {station} under category {crime_head}. "
            f"Current status: {status}. Accused involved: {accused_str}. Brief facts: {facts}"
        )

        doc = CaseKnowledgeDocument(
            entity_id=str(fir_no).upper(),
            fir_number=str(fir_no),
            crime_type=crime_head,
            crime_stage=status,
            registration_date=str(r.get("CrimeRegisteredDate", "")),
            accused_list=accused_rows or [],
            station_id=int(station_id),
            district_id=int(district_id) if district_id else None,
            station_name=station,
            summary_text=summary,
        )

        await self.store.save_document(doc)
        # Invalidate stale embedding — will be re-encoded on next semantic search
        await embedding_cache.invalidate(str(fir_no).upper())
        return doc

    async def handle_event(self, event: DomainEvent):
        """Handler for EventBus triggers."""
        await self.reindex_case(event.entity_id)


class OfficerIndexer:
    """Indexes officer knowledge documents."""

    def __init__(self, store: BaseKnowledgeStore = default_knowledge_store):
        self.store = store

    async def reindex_officer(self, officer_id: str) -> OfficerKnowledgeDocument | None:
        doc = OfficerKnowledgeDocument(
            entity_id=str(officer_id),
            badge_number=str(officer_id),
            officer_name=f"Officer #{officer_id}",
            rank="Inspector",
            station_id=14,
            summary_text=f"Officer badge #{officer_id} active duty profile."
        )
        await self.store.save_document(doc)
        return doc

    async def handle_event(self, event: DomainEvent):
        await self.reindex_officer(event.entity_id)


class AccusedIndexer:
    """Indexes accused entity knowledge documents."""

    def __init__(self, store: BaseKnowledgeStore = default_knowledge_store):
        self.store = store

    async def reindex_accused(self, accused_name: str) -> AccusedKnowledgeDocument | None:
        doc = AccusedKnowledgeDocument(
            entity_id=str(accused_name).lower(),
            accused_name=str(accused_name),
            status="Under Investigation",
            station_id=14,
            summary_text=f"Accused profile for {accused_name}."
        )
        await self.store.save_document(doc)
        return doc

    async def handle_event(self, event: DomainEvent):
        await self.reindex_accused(event.entity_id)


# Global indexer instances
case_indexer = CaseIndexer()
officer_indexer = OfficerIndexer()
accused_indexer = AccusedIndexer()


def register_indexer_subscribers(bus=global_event_bus):
    """Wire up indexers to event bus."""
    bus.subscribe(EventType.CASE_CREATED, case_indexer.handle_event)
    bus.subscribe(EventType.CASE_UPDATED, case_indexer.handle_event)
    bus.subscribe(EventType.EVIDENCE_ADDED, case_indexer.handle_event)
    bus.subscribe(EventType.OFFICER_ASSIGNED, officer_indexer.handle_event)
    bus.subscribe(EventType.ACCUSED_UPDATED, accused_indexer.handle_event)
