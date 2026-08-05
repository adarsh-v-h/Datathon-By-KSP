"""
Unit tests for backend/pipeline/intent_router.py
Verifies proper classification into ENTITY_CENTRIC, ANALYTICAL, and SEMANTIC intent types.
"""

import pytest
from pipeline.intent_router import IntentRouter, IntentType


def test_entity_centric_classification():
    queries = [
        ("Summarize FIR 284", "284"),
        ("Show details of case 105", "105"),
        ("What is the status of FIR 50?", "50"),
        ("Show complete accused profile of Mahesh Gowda", None),
        ("Show evidence timeline for case 2", "2"),
    ]
    for q, expected_id in queries:
        res = IntentRouter.classify(q)
        assert res.intent == IntentType.ENTITY_CENTRIC, f"Failed for '{q}': got {res.intent}"
        if expected_id:
            assert res.entity_id == expected_id, f"Expected entity_id '{expected_id}', got '{res.entity_id}'"


def test_analytical_classification():
    queries = [
        "How many open cases are there in total?",
        "Count total crime cases registered by district",
        "Show monthly breakdown of theft cases in 2024",
        "Which station has the highest number of pending investigations?",
        "List top 5 crime subheads with highest case volume",
    ]
    for q in queries:
        res = IntentRouter.classify(q)
        assert res.intent == IntentType.ANALYTICAL, f"Failed for '{q}': got {res.intent}"


def test_semantic_classification():
    queries = [
        "Find cases involving chain snatching modus operandi near bus stops",
        "Show similar cyber fraud cases involving fake OTPs",
        "List cases with similar evidence patterns of night burglary",
    ]
    for q in queries:
        res = IntentRouter.classify(q)
        assert res.intent == IntentType.SEMANTIC, f"Failed for '{q}': got {res.intent}"
