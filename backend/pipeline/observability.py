"""
Observability & Pipeline Metrics Collector
Tracks real-time system metrics:
- Queue length & queue processing latency
- Knowledge Store document counts
- Indexing failures & freshness delay percentiles (P50, P95, Max)
- Stage-by-stage latency breakdowns (Router, Knowledge Store Retrieval, LLM Inference, Total End-to-End)
"""

import time
import os
import sys
import statistics
from dataclasses import dataclass, field
from typing import Any

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from pipeline.event_bus import global_event_bus


@dataclass
class StageLatencyBreakdown:
    router_ms: float = 0.0
    retrieval_ms: float = 0.0
    llm_inference_ms: float = 0.0
    total_end_to_end_ms: float = 0.0

    def to_dict(self) -> dict[str, float]:
        return {
            "router_ms": round(self.router_ms, 2),
            "retrieval_ms": round(self.retrieval_ms, 2),
            "llm_inference_ms": round(self.llm_inference_ms, 2),
            "total_end_to_end_ms": round(self.total_end_to_end_ms, 2),
        }


class MetricsCollector:
    """Singleton metrics registry for system observability."""

    def __init__(self):
        self._indexing_times: list[float] = []
        self._failed_indexing_count: int = 0
        self._stage_history: list[dict[str, Any]] = []
        self._degraded_fallback_count: int = 0
        self._degraded_fallback_reasons: list[dict[str, Any]] = []

    def record_indexing_time(self, duration_ms: float, success: bool = True):
        self._indexing_times.append(duration_ms)
        if not success:
            self._failed_indexing_count += 1

    def record_degraded_fallback(self, component: str, reason: str, exc: Exception | None = None):
        self._degraded_fallback_count += 1
        self._degraded_fallback_reasons.append({
            "timestamp": time.time(),
            "component": component,
            "reason": reason,
            "exception": str(exc) if exc else None
        })

    def record_stage_breakdown(self, prompt: str, breakdown: StageLatencyBreakdown):
        self._stage_history.append({
            "timestamp": time.time(),
            "prompt": prompt[:50],
            "breakdown": breakdown.to_dict()
        })

    def get_summary(self) -> dict[str, Any]:
        if not self._indexing_times:
            p50 = p95 = pmax = avg_indexing = 0.0
        else:
            s_times = sorted(self._indexing_times)
            avg_indexing = statistics.mean(s_times)
            p50 = statistics.median(s_times)
            pmax = max(s_times)
            p95_idx = int(len(s_times) * 0.95)
            p95 = s_times[min(p95_idx, len(s_times) - 1)]

        return {
            "queue_length": global_event_bus.queue_length,
            "processed_events": global_event_bus.processed_count,
            "deduped_events": global_event_bus.deduped_count,
            "avg_indexing_delay_ms": round(avg_indexing, 2),
            "p50_indexing_delay_ms": round(p50, 2),
            "p95_indexing_delay_ms": round(p95, 2),
            "max_indexing_delay_ms": round(pmax, 2),
            "failed_indexing_count": self._failed_indexing_count,
            "degraded_fallback_count": self._degraded_fallback_count,
            "recent_degraded_fallbacks": self._degraded_fallback_reasons[-10:],
            "total_queries_measured": len(self._stage_history),
        }


metrics_collector = MetricsCollector()
