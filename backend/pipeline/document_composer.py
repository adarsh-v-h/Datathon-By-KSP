"""
Document Composer Module
Decouples data fetching from document synthesis & representation.
Transforms raw multi-table relational data into:
- Structured versioned CaseKnowledgeDocument
- Curated semantic embedding text representation (FIR summary + MO + acts/sections + accused + timeline)
- Document indexing status and version tracking
"""

import sys
import os
from typing import Any

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from db.entity_documents import CaseKnowledgeDocument


class DocumentComposer:
    """Synthesizes raw entity facts into versioned AI Knowledge Documents."""

    PROMPT_VERSION = "v1.0"

    @classmethod
    def compose_case_document(
        cls,
        case_row: dict[str, Any],
        accused_list: list[dict[str, Any]],
        victim_list: list[dict[str, Any]],
        evidence_list: list[dict[str, Any]],
        timeline_list: list[dict[str, Any]],
        acts_sections: list[str],
        risk_score: float = 0.0,
        officer_info: dict[str, Any] | None = None
    ) -> CaseKnowledgeDocument:
        fir_no = str(case_row.get("CrimeNo") or case_row.get("CaseMasterID") or "UNKNOWN")
        crime_head = case_row.get("CrimeHeadName") or case_row.get("CrimeType") or "General Crime"
        facts = case_row.get("BriefFacts") or "No detailed narrative provided."
        status = case_row.get("CaseStatusName") or "Under Investigation"
        station_name = case_row.get("UnitName") or "Station"
        station_id = case_row.get("PoliceStationID") or case_row.get("UnitID") or 14
        district_id = case_row.get("DistrictID")

        # Format Accused Summary
        accused_names = [a.get("AccusedName") for a in accused_list if a.get("AccusedName")]
        accused_str = ", ".join(accused_names) if accused_names else "None listed"

        # Format Victim Summary
        victim_names = [v.get("VictimName") for v in victim_list if v.get("VictimName")]
        victim_str = ", ".join(victim_names) if victim_names else "None listed"

        # Format Acts & Sections
        sections_str = ", ".join(acts_sections) if acts_sections else "IPC Sections"

        # Format Evidence Summary
        evidence_types = [e.get("ItemType") or e.get("Description") for e in evidence_list if e]
        evidence_str = ", ".join([str(x) for x in evidence_types if x]) or "No physical evidence recorded"

        # Formulate Human-readable Intelligence Note (Summary Text)
        summary_prose = (
            f"FIR #{fir_no} [{status}] registered at {station_name} under {crime_head}. "
            f"Sections invoked: {sections_str}. "
            f"Accused: {accused_str}. Victims: {victim_str}. "
            f"Brief Facts: {facts} "
            f"Evidence: {evidence_str}. Risk Rating: {risk_score}/10."
        )

        # Build Curated Semantic Embedding Text
        # Curated text focuses on semantic fingerprints (MO, FIR summary, acts/sections, accused, timeline)
        curated_embedding = (
            f"FIR: {fir_no} | Category: {crime_head} | Station: {station_name} | "
            f"Modus Operandi & Facts: {facts} | "
            f"Acts & Sections: {sections_str} | Accused: {accused_str} | "
            f"Evidence Types: {evidence_str}"
        )

        doc = CaseKnowledgeDocument(
            entity_id=fir_no.upper(),
            fir_number=fir_no,
            crime_type=crime_head,
            crime_stage=status,
            registration_date=str(case_row.get("CrimeRegisteredDate", "")),
            acts_sections=acts_sections,
            accused_list=accused_list,
            victim_list=victim_list,
            evidence_list=evidence_list,
            investigation_timeline=timeline_list,
            risk_score=risk_score,
            investigating_officer=officer_info or {},
            station_name=station_name,
            station_id=int(station_id) if station_id else 14,
            district_id=int(district_id) if district_id else None,
            summary_text=summary_prose,
            curated_embedding_text=curated_embedding,
            status="READY",
            prompt_version=cls.PROMPT_VERSION,
        )
        return doc
