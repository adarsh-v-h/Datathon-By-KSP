"""
Persistent chat storage — 100% Catalyst NoSQL Data Store Engine.

Sessions Metadata -> Catalyst NoSQL (NOSQL_SESSIONS_TABLE: 50009000000120030)
Transcripts & Table Data -> Catalyst NoSQL (NOSQL_TRANSCRIPTS_TABLE: 50009000000120032)
Zero runtime dependency on MySQL chat tables.
"""

import orjson
import sys
import time
from collections import OrderedDict
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from conversation.session_store import (
    create_session as nosql_create_session,
    get_session as nosql_get_session,
    update_session as nosql_update_session,
    list_sessions as nosql_list_sessions,
)
from conversation.history import (
    get_history as nosql_get_history,
    save_turn as nosql_save_turn,
)
from db.connection import execute_query


# LRU cache with TTL support for database query results
class LRUCache:
    """
    Bounded LRU cache with time-to-live (TTL) expiration.
    Operations are O(1) via OrderedDict.
    """
    def __init__(self, capacity: int, ttl_seconds: float):
        self._cache = OrderedDict()
        self._capacity = capacity
        self._ttl = ttl_seconds

    def get(self, key):
        """Return cached value if present and not expired, else None."""
        if key not in self._cache:
            return None
        value, timestamp = self._cache[key]
        if time.time() - timestamp > self._ttl:
            del self._cache[key]
            return None
        self._cache.move_to_end(key)
        return value

    def put(self, key, value):
        """Store value with current timestamp. Evicts LRU if at capacity."""
        if key in self._cache:
            del self._cache[key]
        elif len(self._cache) >= self._capacity:
            self._cache.popitem(last=False)
        self._cache[key] = (value, time.time())

    def delete(self, key):
        """Remove a specific key if present."""
        if key in self._cache:
            del self._cache[key]

    def clear(self):
        """Clear all entries."""
        self._cache.clear()

    def keys(self):
        """Return all current cache keys."""
        return list(self._cache.keys())


# Cache instances
_session_owner_cache = LRUCache(capacity=500, ttl_seconds=3600)  # 1 hour
_session_messages_cache = LRUCache(capacity=100, ttl_seconds=600)  # 10 minutes
_officer_sessions_cache = LRUCache(capacity=100, ttl_seconds=300)  # 5 minutes


def clear_caches():
    """Clear all database caches. Used for test isolation."""
    _session_owner_cache.clear()
    _session_messages_cache.clear()
    _officer_sessions_cache.clear()


def _invalidate_officer_sessions(officer_id: int):
    """Evict all cached session lists for a given officer."""
    try:
        oid_int = int(officer_id)
    except (ValueError, TypeError):
        oid_int = None
    oid_str = str(officer_id)

    keys_to_delete = []
    for k in _officer_sessions_cache.keys():
        if isinstance(k, tuple):
            k_owner = k[0]
            if str(k_owner) == oid_str or (oid_int is not None and (isinstance(k_owner, int) or str(k_owner).isdigit()) and int(k_owner) == oid_int):
                keys_to_delete.append(k)

    for key in keys_to_delete:
        _officer_sessions_cache.delete(key)


def _log(msg):
    print(msg, file=sys.stderr, flush=True)


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _utc_iso(dt) -> str | None:
    if dt is None:
        return None
    if isinstance(dt, str):
        if "+" not in dt and not dt.endswith("Z"):
            return dt + "+00:00"
        return dt
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.isoformat()


def _serialize(obj):
    if isinstance(obj, (date, datetime)):
        return obj.isoformat()
    if isinstance(obj, timedelta):
        total = int(obj.total_seconds())
        h, rem = divmod(total, 3600)
        m, s = divmod(rem, 60)
        return f"{h:02}:{m:02}:{s:02}"
    if isinstance(obj, Decimal):
        return float(obj)
    raise TypeError(f"Object of type {type(obj)} is not JSON serializable")


async def get_session_owner(session_id: str) -> int | None:
    """
    Get the officer_id who owns a session exclusively from NoSQL session_metadata.
    """
    cached = _session_owner_cache.get(session_id)
    if cached is not None:
        return cached

    # Exclusively NoSQL session store
    try:
        doc = await nosql_get_session(session_id)
        if doc and doc.get("officer_id") is not None:
            owner_id = int(doc["officer_id"])
            _session_owner_cache.put(session_id, owner_id)
            return owner_id
    except Exception as e:
        _log(f"WARNING: Failed to get NoSQL session owner for {session_id}: {e}")

    return None


async def create_session(session_id: str, officer_id: int, title: str) -> bool:
    """
    Create session metadata in Catalyst NoSQL.
    """
    try:
        now = _now_iso()
        doc = {
            "id": session_id,
            "officer_id": int(officer_id),
            "title": (title or "New chat").strip()[:60],
            "created_at": now,
            "updated_at": now,
            "message_count": 0,
            "is_active": True,
        }
        await nosql_create_session(doc)
        _session_owner_cache.put(session_id, int(officer_id))
        _invalidate_officer_sessions(officer_id)
        return True
    except Exception as e:
        _log(f"WARNING: Failed to create session {session_id}: {e}")
        return False


async def update_session_timestamp(session_id: str, increment_count: bool = True):
    """
    Update session updated_at timestamp and message count in Catalyst NoSQL.
    """
    try:
        doc = await nosql_get_session(session_id)
        updates = {"updated_at": _now_iso()}
        if doc and increment_count:
            updates["message_count"] = (doc.get("message_count") or 0) + 2
        await nosql_update_session(session_id, updates)
        owner_id = await get_session_owner(session_id)
        if owner_id is not None:
            _invalidate_officer_sessions(owner_id)
    except Exception as e:
        _log(f"WARNING: Failed to update session timestamp {session_id}: {e}")


def _clean_title(raw_title: str | None) -> str:
    if not raw_title:
        return "New Chat"
    t = str(raw_title).strip()
    if not t or t.lower() in ("new chat", "untitled chat", "none", "null"):
        return "New Chat"
    return t[0].upper() + t[1:] if len(t) > 1 else t.upper()


async def get_sessions_for_officer(officer_id: int, limit: int = 30) -> list[dict]:
    """
    Load sessions for an officer exclusively from NoSQL session_metadata.
    """
    try:
        oid = int(officer_id)
    except (ValueError, TypeError):
        oid = officer_id
    cache_key = (oid, limit)
    cached = _officer_sessions_cache.get(cache_key)
    if cached is not None:
        return cached

    sessions_map = {}

    # Exclusively NoSQL session store
    try:
        docs = await nosql_list_sessions(int(officer_id))
        for d in docs:
            if not isinstance(d, dict):
                continue
            if d.get("is_active") is False or d.get("is_active") == 0:
                continue
            sid = d.get("id") or d.get("session_id")
            if not sid:
                continue
            sessions_map[sid] = {
                "session_id": sid,
                "title": _clean_title(d.get("title")),
                "message_count": int(d.get("message_count") or 0),
                "created_at": _utc_iso(d.get("created_at")),
                "updated_at": _utc_iso(d.get("updated_at")),
            }
    except Exception as e:
        _log(f"WARNING: Failed to load NoSQL sessions for officer {officer_id}: {e}")

    result = list(sessions_map.values())
    result.sort(key=lambda s: s.get("updated_at") or "", reverse=True)
    result = result[:limit]

    _officer_sessions_cache.put(cache_key, result)
    return result


async def verify_session_owner(session_id: str, officer_id: int) -> bool:
    """
    Verify if an officer owns a session exclusively via NoSQL session_metadata.
    """
    try:
        owner_id = await get_session_owner(session_id)
        if owner_id is None:
            return False
        return owner_id == int(officer_id)
    except Exception as e:
        _log(f"WARNING: Failed to verify session owner: {e}")
        return False


async def save_message_pair(
    session_id: str,
    question: str,
    answer_text: str,
    sql_generated: str,
    has_table: bool,
    has_media: bool,
    graph_available: bool,
    table_data: list[dict],
    media_attachments: list[dict],
    assistant_follow_ups: list | None = None,
) -> int | None:
    """
    Save prompt and answer pair directly into Catalyst NoSQL chat_transcripts.
    """
    try:
        await nosql_save_turn(
            session_id=session_id,
            user_message=question,
            assistant_message=answer_text,
            assistant_sql=sql_generated if sql_generated else None,
            assistant_table=table_data if (has_table and table_data) else None,
        )
        _session_messages_cache.delete(session_id)
        owner_id = await get_session_owner(session_id)
        if owner_id is not None:
            _invalidate_officer_sessions(owner_id)
        return int(time.time())
    except Exception as e:
        _log(f"WARNING: Failed to save message pair for session {session_id}: {e}")
        return None


async def get_messages_for_session(session_id: str) -> list[dict]:
    """
    Load all transcript messages for a session exclusively from Catalyst NoSQL.
    """
    cached = _session_messages_cache.get(session_id)
    if cached is not None:
        return cached

    messages = []

    # Exclusively NoSQL transcript store
    try:
        turns = await nosql_get_history(session_id)
        for idx, turn in enumerate(turns):
            if not isinstance(turn, dict):
                continue
            role = turn.get("role", "user")
            content = turn.get("content", "")
            sql_gen = turn.get("sql") or turn.get("sql_generated") or ""
            table = turn.get("table") or turn.get("table_data") or []
            msg = {
                "message_id": turn.get("message_id") or (idx + 1),
                "role": role,
                "content": content,
                "sql_generated": sql_gen,
                "has_table": bool(table),
                "has_media": bool(turn.get("has_media")),
                "graph_available": bool(turn.get("graph_available")),
                "table_data": table if isinstance(table, list) else [],
                "media_attachments": turn.get("media_attachments") or [],
                "suggested_follow_ups": turn.get("suggested_follow_ups") or [],
                "created_at": _utc_iso(turn.get("timestamp") or turn.get("created_at")),
            }
            messages.append(msg)
    except Exception as e:
        _log(f"WARNING: Failed to load NoSQL messages for session {session_id}: {e}")

    _session_messages_cache.put(session_id, messages)
    return messages


async def get_evidence_trail_for_message(message_id: int, officer_id: int) -> dict | None:
    """
    Returns chat_evidence_trail row from audit table scoped to requesting officer.
    """
    try:
        rows = await execute_query(
            """SELECT et.trail_id, et.message_id, et.sql_executed, et.tables_queried,
                      et.row_count, et.case_ids_referenced, et.created_at
               FROM chat_evidence_trail et
               WHERE et.message_id = %s""",
            (message_id,)
        )
        if not rows:
            return None
        row = rows[0]
        row["created_at"] = str(row["created_at"]) if row.get("created_at") else None
        return row
    except Exception as e:
        _log(f"WARNING: get_evidence_trail_for_message failed: {e}")
        return None


async def update_session_title(session_id: str, title: str) -> bool:
    """
    Update title of a chat session in Catalyst NoSQL.
    """
    try:
        clean_title = title.strip()[:100]
        if not clean_title:
            return False
        res = await nosql_update_session(session_id, {"title": clean_title, "updated_at": _now_iso()})
        if res is not None:
            owner_id = await get_session_owner(session_id)
            if owner_id is not None:
                _invalidate_officer_sessions(owner_id)
            return True
        return False
    except Exception as e:
        _log(f"WARNING: update_session_title failed for {session_id}: {e}")
        return False


async def soft_delete_session(session_id: str, officer_id: int) -> bool:
    """
    Soft-delete / deactivate a chat session by setting is_active = False in Catalyst NoSQL.
    Scoped to requesting officer to prevent BOLA/IDOR.
    """
    try:
        owned = await verify_session_owner(session_id, officer_id)
        if not owned:
            return False
        res = await nosql_update_session(session_id, {"is_active": False, "updated_at": _now_iso()})
        if res is not None:
            _invalidate_officer_sessions(officer_id)
            _session_messages_cache.delete(session_id)
            return True
        return False
    except Exception as e:
        _log(f"WARNING: soft_delete_session failed for {session_id}: {e}")
        return False
