"""
Catalyst Cache client — thin async wrapper over the Catalyst Cache REST API.

Provides automatic 3-Segment Cache routing:
1. CACHE_SEGMENT_SECURITY    (login_fail_*)
2. CACHE_SEGMENT_AI_LIMITS   (rate_limit_station_*, last_warm_ping)
3. CACHE_SEGMENT_PRECOMPUTE  (analytics_dashboard_data, intelligence_ticker_data)
"""

from config.settings import get
from config.catalyst_token import get_access_token
from http_client import get_http_client


class CacheError(Exception):
    """Raised when a Catalyst Cache operation fails."""
    pass


def _cache_base_url() -> str:
    """Resolve the base project URL for Cache API calls."""
    base = get("CACHE_BASE_URL").rstrip("/")
    if base.endswith("/cache"):
        base = base[: -len("/cache")]
    return base


async def _cache_headers() -> dict:
    return {
        "Authorization": f"Zoho-oauthtoken {await get_access_token()}",
        "Content-Type": "application/json",
        "CATALYST-ORG": get("CATALYST_ORG_ID"),
    }


def resolve_segment_id_for_key(key: str) -> str:
    """
    Route keys to dedicated Cache Segments to avoid LRU eviction collisions:
    - login_fail_*                             -> CACHE_SEGMENT_SECURITY
    - rate_limit_station_* / last_warm_ping    -> CACHE_SEGMENT_AI_LIMITS
    - analytics_dashboard_data / ticker_data  -> CACHE_SEGMENT_PRECOMPUTE
    """
    try:
        if key.startswith("login_fail_"):
            seg = get("CACHE_SEGMENT_SECURITY")
            if seg:
                return seg
        if key.startswith("rate_limit_") or key == "last_warm_ping":
            seg = get("CACHE_SEGMENT_AI_LIMITS")
            if seg:
                return seg
        if key in ("analytics_dashboard_data", "intelligence_ticker_data"):
            seg = get("CACHE_SEGMENT_PRECOMPUTE")
            if seg:
                return seg

    except Exception:
        pass

    # Fallback to general cache segment ID
    try:
        return get("CACHE_SEGMENT_ID")
    except Exception:
        return "50009000000018019"


async def get_value(key: str, timeout: float = 5.0) -> str | None:
    """Fetch a cache value by key from its routed segment. Returns None if absent or on error."""
    try:
        segment = resolve_segment_id_for_key(key)
        url = f"{_cache_base_url()}/segment/{segment}/cache"
        client = get_http_client()
        resp = await client.get(
            url, headers=await _cache_headers(), params={"cacheKey": key}, timeout=timeout
        )
        if resp.status_code == 401:
            from config.catalyst_token import invalidate
            invalidate()
            resp = await client.get(
                url, headers=await _cache_headers(), params={"cacheKey": key}, timeout=timeout
            )

        if resp.status_code == 200:
            data = (resp.json() or {}).get("data") or {}
            val = data.get("cache_value")
            return val if val is not None else None
        if resp.status_code in (204, 404):
            return None
        import sys
        print(f"WARNING: Cache GET {key} (segment {segment}) returned {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
        return None
    except Exception as e:
        import sys
        print(f"WARNING: Cache GET {key} failed: {e}", file=sys.stderr)
        return None


async def put_value(key: str, value: str, expiry_in_hours: int = 7, timeout: float = 5.0) -> bool:
    """Insert or update a cache key in its routed segment. Returns False on error without throwing."""
    try:
        segment = resolve_segment_id_for_key(key)
        url = f"{_cache_base_url()}/segment/{segment}/cache"
        payload = {"cache_name": key, "cache_value": str(value), "expiry_in_hours": expiry_in_hours}
        client = get_http_client()
        resp = await client.post(url, headers=await _cache_headers(), json=payload, timeout=timeout)
        if resp.status_code == 401:
            from config.catalyst_token import invalidate
            invalidate()
            resp = await client.post(url, headers=await _cache_headers(), json=payload, timeout=timeout)

        if resp.status_code in (200, 201):
            return True
        resp = await client.put(url, headers=await _cache_headers(), json=payload, timeout=timeout)
        if resp.status_code in (200, 201):
            return True
        import sys
        print(f"WARNING: Cache PUT {key} (segment {segment}) returned {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
        return False
    except Exception as e:
        import sys
        print(f"WARNING: Cache PUT {key} failed: {e}", file=sys.stderr)
        return False


async def delete_value(key: str, timeout: float = 5.0) -> bool:
    """Delete a cache key from its routed segment. Returns True on error/absent without throwing."""
    try:
        segment = resolve_segment_id_for_key(key)
        url = f"{_cache_base_url()}/segment/{segment}/cache"
        client = get_http_client()
        resp = await client.delete(
            url, headers=await _cache_headers(), params={"cacheKey": key}, timeout=timeout
        )
        if resp.status_code == 401:
            from config.catalyst_token import invalidate
            invalidate()
            resp = await client.delete(
                url, headers=await _cache_headers(), params={"cacheKey": key}, timeout=timeout
            )

        if resp.status_code in (200, 204, 404):
            return True
        import sys
        print(f"WARNING: Cache DELETE {key} (segment {segment}) returned {resp.status_code}: {resp.text[:200]}", file=sys.stderr)
        return True
    except Exception as e:
        import sys
        print(f"WARNING: Cache DELETE {key} failed: {e}", file=sys.stderr)
        return True
