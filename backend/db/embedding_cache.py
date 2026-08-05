"""
Embedding Cache Module — Zoho NoSQL-backed with in-process LRU layer.

Architecture:
  L1: In-process OrderedDict LRU (20 slots, microsecond access)
  L2: Zoho NoSQL CACHE_KNOWLEDGE_TABLE (persisted across restarts, ~10-50ms)
  L3: Re-compute via sentence_transformer model + write back to L2 and L1

Why not HNSW here:
  HNSW is an approximate nearest-neighbor graph index. It beats brute-force
  cosine similarity only beyond ~10,000 vectors. With 100-300 case documents,
  the graph traversal overhead of HNSW exceeds a simple numpy dot product loop.
  Our actual bottleneck is the transformer encode() call on every request — not
  the similarity computation. Caching embeddings eliminates that bottleneck.

Cache key:   entity_id of the KnowledgeDocument (e.g. the FIR/case number)
Cache value: numpy float32 embedding vector serialized as base64 string in NoSQL
             (Zoho supports Binary type — we base64-encode the numpy bytes)

Invalidation: when a case is reindexed (entity_id saved to KnowledgeStore),
  the indexer calls embedding_cache.invalidate(entity_id) to evict L1 + L2.
"""

import os
import sys
import base64
import struct
from collections import OrderedDict
from typing import Optional

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------
_CACHE_TABLE = os.getenv("CACHE_KNOWLEDGE_TABLE", "50009000000185009")
_L1_MAX_SIZE = 20          # maximum in-process LRU slots
_EMBEDDING_DIM_SENTINEL = 0  # 0 means "unknown until first encode"


# ---------------------------------------------------------------------------
# Helpers: numpy <-> base64 bytes serialization
# (avoids storing 384 Catalyst "N" typed list entries per vector)
# ---------------------------------------------------------------------------

def _vec_to_b64(vec) -> str:
    """Serialize a numpy float32 array to a base64 string."""
    # tolist() then pack as little-endian float32 array
    raw_bytes = struct.pack(f"<{len(vec)}f", *vec.tolist())
    return base64.b64encode(raw_bytes).decode("ascii")


def _b64_to_vec(b64: str):
    """Deserialize a base64 string back to a numpy float32 array."""
    import numpy as np
    raw_bytes = base64.b64decode(b64)
    n = len(raw_bytes) // 4  # 4 bytes per float32
    floats = struct.unpack(f"<{n}f", raw_bytes)
    return np.array(floats, dtype=np.float32)


# ---------------------------------------------------------------------------
# EmbeddingCache
# ---------------------------------------------------------------------------

class EmbeddingCache:
    """
    Two-layer embedding cache.

    L1: In-process OrderedDict LRU — O(1) get/set, evicts LRU when full.
    L2: Zoho NoSQL CACHE_KNOWLEDGE_TABLE — persisted, survives restarts.

    Usage:
        cache = EmbeddingCache()
        vec = await cache.get(entity_id)       # None if miss
        await cache.put(entity_id, np_vec)     # write L1 + L2
        await cache.invalidate(entity_id)      # evict L1 + L2 on reindex
    """

    def __init__(self, table: str = _CACHE_TABLE, l1_max: int = _L1_MAX_SIZE):
        self._table = table
        self._l1_max = l1_max
        # OrderedDict used as LRU: newest at end, evict from front
        self._l1: OrderedDict[str, object] = OrderedDict()

    # ------------------------------------------------------------------
    # L1 helpers
    # ------------------------------------------------------------------

    def _l1_get(self, entity_id: str):
        """Return vector from L1 or None. Moves hit to end (most-recently-used)."""
        if entity_id in self._l1:
            self._l1.move_to_end(entity_id)
            return self._l1[entity_id]
        return None

    def _l1_put(self, entity_id: str, vec) -> None:
        """Insert or refresh vector in L1. Evicts LRU entry if at capacity."""
        if entity_id in self._l1:
            self._l1.move_to_end(entity_id)
        else:
            if len(self._l1) >= self._l1_max:
                evicted_key, _ = self._l1.popitem(last=False)
                _ = evicted_key  # could log if needed
        self._l1[entity_id] = vec

    def _l1_evict(self, entity_id: str) -> None:
        self._l1.pop(entity_id, None)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    async def get(self, entity_id: str):
        """
        Return cached embedding vector for entity_id, or None on miss.
        Checks L1 first, then L2 (NoSQL). On L2 hit, populates L1.
        """
        # L1 check — zero latency
        vec = self._l1_get(entity_id)
        if vec is not None:
            return vec

        # L2 check — NoSQL
        try:
            from db.nosql_client import get_document as nosql_get
            row = await nosql_get(self._table, f"EMB_{entity_id}")
            if row and row.get("embedding_b64"):
                vec = _b64_to_vec(row["embedding_b64"])
                self._l1_put(entity_id, vec)  # populate L1 from L2
                return vec
        except Exception as e:
            print(f"[EmbeddingCache] L2 get failed for {entity_id}: {e}", file=sys.stderr)

        return None  # full cache miss — caller must re-encode

    async def put(self, entity_id: str, vec) -> None:
        """
        Store embedding vector in both L1 (immediate) and L2 (NoSQL, async).
        Silently tolerates NoSQL failures — L1 still works.
        """
        self._l1_put(entity_id, vec)

        try:
            from db.nosql_client import (
                get_document as nosql_get,
                insert_document as nosql_insert,
                update_document as nosql_update,
            )
            key = f"EMB_{entity_id}"
            b64 = _vec_to_b64(vec)
            payload = {
                "id": key,
                "entity_id": entity_id,
                "embedding_b64": b64,
                "dim": len(vec),
                "model": os.getenv("VECTOR_MODEL", "tfidf"),
            }
            existing = await nosql_get(self._table, key)
            if existing:
                await nosql_update(self._table, key, payload)
            else:
                await nosql_insert(self._table, key, payload)
        except Exception as e:
            print(f"[EmbeddingCache] L2 put failed for {entity_id}: {e}", file=sys.stderr)

    async def invalidate(self, entity_id: str) -> None:
        """
        Evict from L1 and delete from L2.
        Call this from indexers when a case document is reindexed.
        """
        self._l1_evict(entity_id)

        try:
            from db.nosql_client import delete_document as nosql_delete
            await nosql_delete(self._table, f"EMB_{entity_id}")
        except Exception as e:
            print(f"[EmbeddingCache] L2 invalidate failed for {entity_id}: {e}", file=sys.stderr)

    def l1_stats(self) -> dict:
        """Return current L1 state for observability/debugging."""
        return {
            "l1_size": len(self._l1),
            "l1_max": self._l1_max,
            "l1_keys": list(self._l1.keys()),
        }


# ---------------------------------------------------------------------------
# Global singleton
# ---------------------------------------------------------------------------
embedding_cache = EmbeddingCache()
