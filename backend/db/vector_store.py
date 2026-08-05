"""
Local Vector Store Module for Semantic Search
Provides vector embedding and cosine similarity search over `curated_embedding_text`.

Supports configurable embedding backends:
- tfidf (Deterministic, zero-cost local fallback)
- all-MiniLM-L6-v2 (Dense transformer embeddings, 384-dim)
- bge-small-en-v1.5 (High precision dense embeddings, 384-dim)

Embedding Cache:
  Document embeddings are cached via EmbeddingCache (L1: in-process LRU of 20 slots,
  L2: Zoho NoSQL CACHE_KNOWLEDGE_TABLE). The transformer encode() call is skipped for
  any document whose embedding is already cached, which eliminates the per-request
  re-encode bottleneck. Only cache misses trigger a model.encode() call.

Why not HNSW:
  HNSW approximate nearest-neighbor graphs are beneficial beyond ~10,000 vectors.
  With 100-300 case documents, brute-force cosine over cached embeddings is faster
  than loading/traversing a serialized HNSW graph from NoSQL on every request.
"""

import sys
import os
import math
import re
import asyncio
from collections import Counter
from typing import Any

backend_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if backend_dir not in sys.path:
    sys.path.insert(0, backend_dir)

from db.knowledge_store import default_knowledge_store, BaseKnowledgeStore
from db.embedding_cache import embedding_cache, EmbeddingCache


def _is_strict_mode() -> bool:
    return os.getenv("STRICT_DEVELOPMENT_MODE", "false").lower() in ("true", "1", "yes")


class LocalVectorStore:
    """
    Local Vector Store for Semantic Similarity Search.
    Supports dense neural transformer embeddings with TF-IDF fallback.
    Document embeddings are resolved via L1/L2 EmbeddingCache before encoding.
    """

    def __init__(
        self,
        knowledge_store: BaseKnowledgeStore = default_knowledge_store,
        model_name: str = "tfidf",
        cache: EmbeddingCache = embedding_cache,
    ):
        self.store = knowledge_store
        self.model_name = model_name
        self._st_model = None
        self._cache = cache

        if model_name != "tfidf":
            try:
                from sentence_transformers import SentenceTransformer
                self._st_model = SentenceTransformer(model_name)
            except Exception as e:
                if _is_strict_mode():
                    raise RuntimeError(f"Dense vector model '{model_name}' failed to load in STRICT_DEVELOPMENT_MODE: {e}") from e
                print(f"[DEGRADED FALLBACK] Dense vector model '{model_name}' failed to load: {e}. Falling back to TF-IDF.", file=sys.stderr, flush=True)
                try:
                    from pipeline.observability import metrics_collector
                    metrics_collector.record_degraded_fallback("VectorStoreModel", model_name, e)
                except Exception:
                    pass
                self.model_name = "tfidf"

    def _tokenize(self, text: str) -> list[str]:
        return re.findall(r"\w+", text.lower())

    def _vectorize_tfidf(self, text: str) -> Counter:
        tokens = self._tokenize(text)
        return Counter(tokens)

    def _cosine_similarity_tfidf(self, vec1: Counter, vec2: Counter) -> float:
        intersection = set(vec1.keys()) & set(vec2.keys())
        numerator = sum([vec1[x] * vec2[x] for x in intersection])

        sum1 = sum([vec1[x] ** 2 for x in vec1.keys()])
        sum2 = sum([vec2[x] ** 2 for x in vec2.keys()])
        denominator = math.sqrt(sum1) * math.sqrt(sum2)

        if not denominator:
            return 0.0
        return float(numerator) / denominator

    async def _get_doc_embedding(self, doc: dict):
        """
        Return the embedding vector for a document.
        Resolution order:
          1. L1 in-process LRU cache (microseconds)
          2. L2 Zoho NoSQL CACHE_KNOWLEDGE_TABLE (~10-50ms)
          3. Re-encode via sentence transformer + write back to L1+L2
        """
        entity_id = doc.get("entity_id") or doc.get("fir_number") or ""

        if entity_id:
            cached = await self._cache.get(entity_id)
            if cached is not None:
                return cached

        # Cache miss — encode and persist
        text = doc.get("curated_embedding_text") or doc.get("summary_text") or ""
        vec = self._st_model.encode(text, convert_to_numpy=True)

        if entity_id:
            await self._cache.put(entity_id, vec)

        return vec

    async def search_similar_cases(
        self,
        query: str,
        station_id: int | None = None,
        limit: int = 5
    ) -> list[dict[str, Any]]:
        """
        Search KnowledgeStore documents for semantic similarity against `curated_embedding_text`.
        Filter results by officer station_id if provided.
        Document embeddings are resolved from cache where available.
        """
        docs = await self.store.search_documents("CASE", station_id=station_id, limit=100)
        if not docs:
            return []

        scored_results = []

        if self._st_model:
            import numpy as np
            q_emb = self._st_model.encode(query, convert_to_numpy=True)
            q_norm = float(np.linalg.norm(q_emb))
            if q_norm == 0:
                return []

            for doc in docs:
                d_emb = await self._get_doc_embedding(doc)
                d_norm = float(np.linalg.norm(d_emb))
                if d_norm == 0:
                    continue
                sim = float(np.dot(q_emb, d_emb) / (q_norm * d_norm))
                if sim > 0.05:
                    scored_results.append({"score": round(sim, 4), "document": doc})
        else:
            query_vec = self._vectorize_tfidf(query)
            for doc in docs:
                embed_text = doc.get("curated_embedding_text") or doc.get("summary_text") or ""
                doc_vec = self._vectorize_tfidf(embed_text)
                score = self._cosine_similarity_tfidf(query_vec, doc_vec)
                if score > 0.05:
                    scored_results.append({"score": round(score, 4), "document": doc})

        scored_results.sort(key=lambda x: x["score"], reverse=True)
        return scored_results[:limit]


# Global vector store instance
default_vector_store = LocalVectorStore()
