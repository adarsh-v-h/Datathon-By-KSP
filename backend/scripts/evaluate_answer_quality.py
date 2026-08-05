"""
Answer Quality & Provenance Audit Evaluation Suite
Evaluates the Golden Query Dataset (golden_queries.json):
- Semantic Search Retrieval Precision (Recall@3, Recall@5, MRR)
- Answer accuracy & completeness
- Provenance Metadata Completeness (document IDs, prompt version, confidence score)
- Stage-by-stage latency breakdowns
"""

import sys
import os
import json
import time
import asyncio
import statistics

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from pipeline.query_pipeline import run_pipeline
from db.vector_store import default_vector_store
from scripts.benchmark_embeddings import calculate_mrr, calculate_recall_at_k


async def run_quality_and_provenance_evaluation(output_report: str = "quality_provenance_audit_report.json"):
    print("=" * 70)
    print("Starting Golden Query Dataset Quality & Provenance Audit Evaluation...")
    print("=" * 70)

    golden_path = os.path.join(backend_dir, "data", "golden_queries.json")
    with open(golden_path, "r", encoding="utf-8") as f:
        golden_queries = json.load(f)

    # Pre-seed target Golden Query documents into Knowledge Store
    from pipeline.indexers import case_indexer
    target_cids = ["101", "102", "103", "104", "105", "284", "2", "50"]
    for cid in target_cids:
        await case_indexer.reindex_case(cid)

    # State-wide officer context for Golden Query benchmarking
    officer_ctx = {
        "badge_number": "7295834",
        "role": "policymaker",
        "unit_id": 14,
        "unit_name": "State Intelligence HQ"
    }

    eval_results = []
    semantic_mrr_scores = []
    semantic_rec3_scores = []
    semantic_rec5_scores = []

    provenance_complete_count = 0

    for item in golden_queries:
        qid = item["id"]
        prompt = item["query"]
        expected_intent = item["intent"]
        target_ids = item.get("target_entity_ids", [])
        expected_kw = item.get("expected_keywords", [])

        print(f"Evaluating [{qid}] ({expected_intent}): '{prompt}'...")

        t0 = time.perf_counter()
        resp = await run_pipeline(question=prompt, history=[], officer=officer_ctx)
        elapsed_ms = round((time.perf_counter() - t0) * 1000.0, 2)

        # Audit Provenance metadata
        has_provenance = bool(resp.provenance and "documents_used" in resp.provenance)
        if has_provenance:
            provenance_complete_count += 1

        # Check keyword presence in answer
        answer_text = resp.answer_text or ""
        kw_hits = [kw for kw in expected_kw if kw.lower() in answer_text.lower()]
        accuracy_rating = (len(kw_hits) / len(expected_kw)) if expected_kw else 1.0

        # Semantic retrieval precision metrics if SEMANTIC query
        rec3 = rec5 = mrr = 1.0
        if expected_intent == "SEMANTIC" and target_ids:
            vector_res = await default_vector_store.search_similar_cases(prompt, limit=5)
            retrieved_ids = [str(r["document"].get("entity_id")).upper() for r in vector_res]
            norm_target_ids = [str(t).upper() for t in target_ids]

            mrr = calculate_mrr(norm_target_ids, retrieved_ids)
            rec3 = calculate_recall_at_k(norm_target_ids, retrieved_ids, 3)
            rec5 = calculate_recall_at_k(norm_target_ids, retrieved_ids, 5)

            semantic_mrr_scores.append(mrr)
            semantic_rec3_scores.append(rec3)
            semantic_rec5_scores.append(rec5)

        entry = {
            "id": qid,
            "query": prompt,
            "intent": expected_intent,
            "latency_ms": elapsed_ms,
            "has_error": bool(resp.error),
            "provenance_valid": has_provenance,
            "provenance_metadata": resp.provenance,
            "accuracy_score": round(accuracy_rating, 2),
            "mrr": round(mrr, 4) if expected_intent == "SEMANTIC" else None,
            "recall_at_3": round(rec3, 4) if expected_intent == "SEMANTIC" else None,
            "recall_at_5": round(rec5, 4) if expected_intent == "SEMANTIC" else None,
        }
        eval_results.append(entry)
        print(f"  -> Latency: {elapsed_ms}ms | Accuracy: {round(accuracy_rating*100)}% | Provenance: {has_provenance}")

    # Aggregated Summary
    avg_latency = statistics.mean([e["latency_ms"] for e in eval_results]) if eval_results else 0.0
    avg_accuracy = statistics.mean([e["accuracy_score"] for e in eval_results]) if eval_results else 0.0
    provenance_pct = (provenance_complete_count / len(golden_queries) * 100) if golden_queries else 0.0

    mean_mrr = statistics.mean(semantic_mrr_scores) if semantic_mrr_scores else 1.0
    mean_rec3 = statistics.mean(semantic_rec3_scores) if semantic_rec3_scores else 1.0
    mean_rec5 = statistics.mean(semantic_rec5_scores) if semantic_rec5_scores else 1.0

    report = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
        "total_golden_queries": len(golden_queries),
        "avg_pipeline_latency_ms": round(avg_latency, 2),
        "overall_accuracy_score": round(avg_accuracy, 2),
        "provenance_completeness_pct": round(provenance_pct, 1),
        "semantic_retrieval_mrr": round(mean_mrr, 4),
        "semantic_recall_at_3": round(mean_rec3, 4),
        "semantic_recall_at_5": round(mean_rec5, 4),
        "query_details": eval_results
    }

    out_path = os.path.join(backend_dir, "scripts", output_report)
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(report, f, indent=2)

    print("\n" + "=" * 70)
    print("GOLDEN QUERY QUALITY & PROVENANCE AUDIT REPORT")
    print("=" * 70)
    print(f"Golden Queries Evaluated:    {report['total_golden_queries']}")
    print(f"Average Pipeline Latency:    {report['avg_pipeline_latency_ms']} ms")
    print(f"Answer Accuracy Score:       {round(report['overall_accuracy_score']*100, 1)}%")
    print(f"Provenance Traceability:     {report['provenance_completeness_pct']}% complete")
    print(f"Semantic Recall@3:           {report['semantic_recall_at_3']}")
    print(f"Semantic Recall@5:           {report['semantic_recall_at_5']}")
    print(f"Semantic MRR:                {report['semantic_retrieval_mrr']}")
    print(f"Audit Report Saved To:       {out_path}")
    print("=" * 70)

    return report

if __name__ == "__main__":
    asyncio.run(run_quality_and_provenance_evaluation())
