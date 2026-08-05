"""
Entity Knowledge Document Models
Defines denormalized, versioned JSON knowledge representations for AI context retrieval.
Every document includes metadata mandatory for security, version tracking, and status monitoring:
- entity_id
- entity_type
- version
- status ("PENDING", "INDEXING", "READY", "FAILED")
- prompt_version
- updated_at
- station_id
- curated_embedding_text
"""

import time
from typing import Any
from pydantic import BaseModel, Field


class BaseKnowledgeDocument(BaseModel):
    entity_id: str
    entity_type: str  # "CASE", "ACCUSED", "OFFICER", "STATION"
    version: int = 1
    status: str = "READY"  # PENDING, INDEXING, READY, FAILED
    prompt_version: str = "v1.0"
    updated_at: float = Field(default_factory=time.time)
    station_id: int | None = None
    district_id: int | None = None
    summary_text: str = ""
    curated_embedding_text: str = ""
    attributes: dict[str, Any] = Field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return self.model_dump()


class CaseKnowledgeDocument(BaseKnowledgeDocument):
    entity_type: str = "CASE"
    fir_number: str = ""
    crime_type: str = ""
    crime_stage: str = ""
    registration_date: str = ""
    acts_sections: list[str] = Field(default_factory=list)
    accused_list: list[dict[str, Any]] = Field(default_factory=list)
    victim_list: list[dict[str, Any]] = Field(default_factory=list)
    evidence_list: list[dict[str, Any]] = Field(default_factory=list)
    investigation_timeline: list[dict[str, Any]] = Field(default_factory=list)
    risk_score: float = 0.0
    investigating_officer: dict[str, Any] = Field(default_factory=dict)
    station_name: str = ""


class AccusedKnowledgeDocument(BaseKnowledgeDocument):
    entity_type: str = "ACCUSED"
    accused_name: str = ""
    alias: str = ""
    associated_firs: list[str] = Field(default_factory=list)
    risk_score: float = 0.0
    status: str = ""


class OfficerKnowledgeDocument(BaseKnowledgeDocument):
    entity_type: str = "OFFICER"
    badge_number: str = ""
    officer_name: str = ""
    rank: str = ""
    assigned_cases: list[str] = Field(default_factory=list)


class StationKnowledgeDocument(BaseKnowledgeDocument):
    entity_type: str = "STATION"
    unit_name: str = ""
    district_name: str = ""
    active_cases_count: int = 0
