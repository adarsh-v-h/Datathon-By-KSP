"""
Storage-Agnostic AI Knowledge Store
Abstract interface + storage drivers for reading/writing denormalized entity documents.
Supports station-level metadata pre-filtering prior to LLM retrieval.
"""

import os
import json
import asyncio
from abc import ABC, abstractmethod
from typing import Any

from db.entity_documents import BaseKnowledgeDocument, CaseKnowledgeDocument


class BaseKnowledgeStore(ABC):
    """Abstract Storage Interface for AI Knowledge Store."""

    @abstractmethod
    async def get_document(self, entity_type: str, entity_id: str) -> dict[str, Any] | None:
        """Fetch entity document by type and ID."""
        pass

    @abstractmethod
    async def save_document(self, doc: BaseKnowledgeDocument) -> bool:
        """Save or update entity document (with version auto-increment)."""
        pass

    @abstractmethod
    async def search_documents(
        self,
        entity_type: str,
        station_id: int | None = None,
        limit: int = 10
    ) -> list[dict[str, Any]]:
        """Query entity documents with station security scoping."""
        pass


class LocalFileKnowledgeStore(BaseKnowledgeStore):
    """Local File System JSON document store driver for local development & testing."""

    def __init__(self, storage_dir: str | None = None):
        if not storage_dir:
            base_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
            storage_dir = os.path.join(base_dir, "data", "knowledge_store")
        self.storage_dir = storage_dir
        os.makedirs(self.storage_dir, exist_ok=True)
        self._lock = asyncio.Lock()

    def _get_path(self, entity_type: str, entity_id: str) -> str:
        clean_type = entity_type.upper()
        clean_id = str(entity_id).replace("/", "_").replace("\\", "_")
        type_dir = os.path.join(self.storage_dir, clean_type)
        os.makedirs(type_dir, exist_ok=True)
        return os.path.join(type_dir, f"{clean_id}.json")

    async def get_document(self, entity_type: str, entity_id: str) -> dict[str, Any] | None:
        path = self._get_path(entity_type, entity_id)
        if not os.path.exists(path):
            return None
        async with self._lock:
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return None

    async def save_document(self, doc: BaseKnowledgeDocument) -> bool:
        path = self._get_path(doc.entity_type, doc.entity_id)
        async with self._lock:
            existing = None
            if os.path.exists(path):
                try:
                    with open(path, "r", encoding="utf-8") as f:
                        existing = json.load(f)
                except Exception:
                    pass

            doc_dict = doc.to_dict()
            if existing:
                doc_dict["version"] = existing.get("version", 0) + 1

            with open(path, "w", encoding="utf-8") as f:
                json.dump(doc_dict, f, indent=2)
            return True

    async def search_documents(
        self,
        entity_type: str,
        station_id: int | None = None,
        limit: int = 10
    ) -> list[dict[str, Any]]:
        type_dir = os.path.join(self.storage_dir, entity_type.upper())
        if not os.path.exists(type_dir):
            return []

        results = []
        async with self._lock:
            for fname in os.listdir(type_dir):
                if not fname.endswith(".json"):
                    continue
                fpath = os.path.join(type_dir, fname)
                try:
                    with open(fpath, "r", encoding="utf-8") as f:
                        data = json.load(f)
                        if station_id is not None and data.get("station_id") != station_id:
                            continue
                        results.append(data)
                        if len(results) >= limit:
                            break
                except Exception:
                    continue
        return results


def _is_strict_mode() -> bool:
    return os.getenv("STRICT_DEVELOPMENT_MODE", "false").lower() in ("true", "1", "yes")


def _log_nosql_fallback(op: str, table_name: str, error: Exception) -> None:
    import sys
    msg = f"[DEGRADED FALLBACK] Zoho Catalyst NoSQL Knowledge Store {op} failed on table '{table_name}': {error}. Falling back to LocalFileKnowledgeStore."
    print(msg, file=sys.stderr, flush=True)
    try:
        from pipeline.observability import metrics_collector
        metrics_collector.record_degraded_fallback("ZohoCatalystNoSQL", f"{op} on table {table_name}", error)
    except Exception:
        pass


class CatalystNoSQLKnowledgeStore(BaseKnowledgeStore):
    """
    Production Zoho Catalyst NoSQL Knowledge Store Driver.

    Writes ONLY to Zoho Catalyst NoSQL (table NOSQL_KNOWLEDGE_TABLE).
    Reads fall back to LocalFileKnowledgeStore ONLY when NoSQL is unreachable.
    NEVER writes to the local filesystem in production — local JSON files
    must never be committed to the repository (backend/data/ is gitignored).
    """

    def __init__(self, table_name: str | None = None):
        try:
            from config.settings import get
            self.table_name = table_name or get("NOSQL_KNOWLEDGE_TABLE")
        except Exception:
            self.table_name = "50009000000120062"  # KSP Knowledge Store NoSQL table
        self._file_fallback = LocalFileKnowledgeStore()

    async def get_document(self, entity_type: str, entity_id: str) -> dict[str, Any] | None:
        doc_key = f"KD_{entity_type.upper()}_{entity_id}"
        try:
            from db.nosql_client import get_document as nosql_get_doc
            row = await nosql_get_doc(self.table_name, doc_key)
            if row:
                doc_json = row.get("document_json") or row.get("data")
                if doc_json:
                    return json.loads(doc_json) if isinstance(doc_json, str) else doc_json
        except Exception as e:
            if _is_strict_mode():
                raise RuntimeError(f"Zoho Catalyst NoSQL get_document failed for '{doc_key}' on table '{self.table_name}': {e}") from e
            _log_nosql_fallback("get_document", self.table_name, e)

        return await self._file_fallback.get_document(entity_type, entity_id)

    async def save_document(self, doc: BaseKnowledgeDocument) -> bool:
        doc_key = f"KD_{doc.entity_type.upper()}_{doc.entity_id}"
        doc_dict = doc.to_dict()

        # Check existing version in NoSQL before writing
        existing = await self.get_document(doc.entity_type, doc.entity_id)
        if existing:
            doc_dict["version"] = existing.get("version", 0) + 1

        try:
            from db.nosql_client import insert_document as nosql_insert_doc, update_document as nosql_update_doc
            payload = {
                "id": doc_key,
                "entity_type": doc.entity_type.upper(),
                "entity_id": str(doc.entity_id),
                "station_id": getattr(doc, "station_id", None) or 0,
                "version": doc_dict.get("version", 1),
                "document_json": json.dumps(doc_dict),
            }
            try:
                return await nosql_insert_doc(self.table_name, doc_key, payload)
            except Exception:
                return await nosql_update_doc(self.table_name, doc_key, payload)
        except Exception as e:
            if _is_strict_mode():
                raise RuntimeError(f"Zoho Catalyst NoSQL save_document failed for '{doc_key}' on table '{self.table_name}': {e}") from e
            _log_nosql_fallback("save_document", self.table_name, e)
            return False

    async def search_documents(
        self,
        entity_type: str,
        station_id: int | None = None,
        limit: int = 10
    ) -> list[dict[str, Any]]:
        try:
            from db.nosql_client import list_documents as nosql_list_docs
            rows = await nosql_list_docs(self.table_name)
            results = []
            for r in rows:
                if not isinstance(r, dict):
                    continue
                if r.get("entity_type") != entity_type.upper():
                    continue
                if station_id is not None and r.get("station_id") != station_id:
                    continue
                doc_json = r.get("document_json") or r.get("data")
                if doc_json:
                    doc = json.loads(doc_json) if isinstance(doc_json, str) else doc_json
                    results.append(doc)
                    if len(results) >= limit:
                        break
            if results:
                return results
        except Exception as e:
            if _is_strict_mode():
                raise RuntimeError(f"Zoho Catalyst NoSQL search_documents failed on table '{self.table_name}': {e}") from e
            _log_nosql_fallback("search_documents", self.table_name, e)

        return await self._file_fallback.search_documents(entity_type, station_id=station_id, limit=limit)


# Production KnowledgeStore singleton (Catalyst NoSQL + Local File Fallback)
default_knowledge_store = CatalystNoSQLKnowledgeStore()
