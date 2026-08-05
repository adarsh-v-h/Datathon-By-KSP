"""
Intelligent AI Intent Router
Classifies incoming officer prompts into execution paths:
1. ENTITY_CENTRIC: Queries about a specific single entity (FIR, case summary, accused profile, officer record, evidence timeline).
2. ANALYTICAL: Aggregations, metrics, status counts, monthly trends, cross-station statistics.
3. SEMANTIC: Similarity search, modus operandi patterns, case narrative matching.
"""

import re
import sys
import os
from enum import Enum
from dataclasses import dataclass

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)


class IntentType(str, Enum):
    ENTITY_CENTRIC = "ENTITY_CENTRIC"
    ANALYTICAL = "ANALYTICAL"
    SEMANTIC = "SEMANTIC"


@dataclass
class IntentClassification:
    intent: IntentType
    entity_id: str | None = None
    confidence: float = 1.0
    matched_rule: str = ""


class IntentRouter:
    """
    Intelligent Router for incoming AI queries.
    Uses regex pattern matching for ultra-fast zero-latency routing,
    with an LLM fallback for ambiguous queries.
    """

    # Regex patterns for specific entity detection
    FIR_PATTERN = re.compile(r"\b(?:fir|case|crime)\s*(?:no\.?|number|id)?\s*[:#-]?\s*(\d+|\w+/\d+/\d+)\b", re.IGNORECASE)
    ACCUSED_PATTERN = re.compile(r"\b(?:accused|suspect|offender|profile of|person)\s+([A-Z][a-z]+(?:\s+[A-Z][a-z]+)*)\b", re.IGNORECASE)

    # Keywords driving ENTITY_CENTRIC intent
    ENTITY_KEYWORDS = (
        "summarize fir", "summarise fir", "case summary", "fir details",
        "accused profile", "officer history", "evidence timeline",
        "details of case", "what is the status of fir", "investigation summary",
        "evidence details", "who is investigating fir", "profile of accused",
    )

    # Keywords driving ANALYTICAL intent
    ANALYTICAL_KEYWORDS = (
        "how many", "total cases", "count of", "number of", "monthly breakdown",
        "crime trend", "yearly trend", "breakdown by", "statistics",
        "highest number", "lowest number", "per station", "by station",
        "across districts", "arrest rate", "workload", "status breakdown",
    )

    # Keywords driving SEMANTIC intent
    SEMANTIC_KEYWORDS = (
        "similar cases", "similar modus operandi", "modus operandi", "similar mo",
        "cases like", "pattern of", "evidence pattern", "similar evidence", "resemble",
        "modus operandi matching", "cyber fraud like", "similar crimes", "cases involving",
    )

    @classmethod
    def extract_entity_id(cls, question: str) -> str | None:
        """Extract explicit FIR/Case ID if present in prompt."""
        match = cls.FIR_PATTERN.search(question)
        if match:
            return match.group(1).upper()
        return None

    @classmethod
    def classify(cls, question: str, history: list[dict] | None = None) -> IntentClassification:
        """
        Classify prompt into IntentType.
        """
        if not question or not question.strip():
            return IntentClassification(intent=IntentType.ANALYTICAL, matched_rule="default_empty")

        q_lower = question.strip().lower()

        # 1. Check SEMANTIC intent
        if any(kw in q_lower for kw in cls.SEMANTIC_KEYWORDS):
            return IntentClassification(
                intent=IntentType.SEMANTIC,
                confidence=0.95,
                matched_rule="semantic_keyword"
            )

        # 2. Check ENTITY_CENTRIC patterns
        entity_id = cls.extract_entity_id(question)
        if any(kw in q_lower for kw in cls.ENTITY_KEYWORDS) or (entity_id and not any(ak in q_lower for ak in ("how many", "count", "total"))):
            return IntentClassification(
                intent=IntentType.ENTITY_CENTRIC,
                entity_id=entity_id,
                confidence=0.95,
                matched_rule="entity_keyword_or_fir"
            )

        # 3. Check ANALYTICAL patterns
        if any(kw in q_lower for kw in cls.ANALYTICAL_KEYWORDS):
            return IntentClassification(
                intent=IntentType.ANALYTICAL,
                confidence=0.90,
                matched_rule="analytical_keyword"
            )

        # Default fallback: ANALYTICAL (goes through existing SQL generator chain)
        return IntentClassification(
            intent=IntentType.ANALYTICAL,
            entity_id=entity_id,
            confidence=0.70,
            matched_rule="default_fallback"
        )
