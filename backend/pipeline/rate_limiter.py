"""
Station-wide request rate limiting using a shared Catalyst Cache directly on the hot path.

WHY per-station (not per-officer):
    Officers at a busy station share the same investigative workload. Rather
    than tracking every individual's quota, we pool a whole police station's
    (Unit.UnitID) quota. The station's cap scales with how many officers work
    there, so a big station gets a big shared budget.

CAP MODEL:
    cap = PER_OFFICER_QUOTA (500) × active_officer_headcount_at_station
    Computed and cached dynamically to prevent MySQL headcount queries on the hot path.

STATIC SLOTS & ROLLING WINDOW:
    Each station occupies exactly one static slot (key) in the Catalyst Cache:
    `rate_limit_station_{unit_id}`.
    
    The slot stores a JSON payload tracking the request counter and the start time
    of a rolling 6-hour window (relative to the station's first request):
    {
        "unit_id": int,
        "count": int,
        "window_start": float (epoch seconds)
    }

    This prevents cache key bloat (never leaves stale keys behind) and naturally distributes
    window rollover timers, avoiding concurrent global reset spikes.

FAIL-OPEN:
    If Catalyst Cache is unreachable we log a warning and fallback to a local fail-open
    allow status. Availability of the tool for officers is prioritized.
"""

import asyncio
import json
import os
import sys
import time
from dataclasses import dataclass

from db.cache_client import get_value, put_value

# ── Tunables ────────────────────────────────────────────────────────────────
PER_OFFICER_QUOTA = int(os.getenv("PER_OFFICER_QUOTA", "500")) # requests per officer per window
WINDOW_SECONDS = 6 * 60 * 60    # 6-hour tumbling window
_CAP_TTL_SECONDS = 3600         # 1-hour local in-memory TTL for station capacities

# ── Cap Cache in Memory ──────────────────────────────────────────────────────
# Caches computed caps locally to avoid redundant Cache or MySQL network requests.
# _local_caps[unit_id] = (cap_value, expiry_timestamp)
_local_caps: dict[int, tuple[int, float]] = {}


# CONTRACT
# takes:  unit_id (int)
# returns: (str) — the Catalyst Cache key for this station slot
# raises:  nothing
# Must start with rate_limit_ to be routed to CACHE_SEGMENT_AI_LIMITS
def _cache_key(unit_id: int) -> str:
    return f"rate_limit_station_{unit_id}"


@dataclass
class RateLimitResult:
    """Outcome of a hot-path check. `allowed=False` → caller returns HTTP 429."""
    allowed: bool
    unit_id: int
    cap: int | None
    used: int
    window_start: float

    # CONTRACT
    # takes:  nothing
    # returns: (int) — epoch seconds when the current window resets
    # raises:  nothing
    @property
    def reset_at(self) -> int:
        return int(self.window_start) + WINDOW_SECONDS

    # CONTRACT
    # takes:  nothing
    # returns: (int) — seconds until the window resets (>= 1), for Retry-After
    # raises:  nothing
    @property
    def retry_after(self) -> int:
        return max(1, self.reset_at - int(time.time()))


# CONTRACT
# takes:  unit_id (int)
# returns: (int) — cap = headcount * PER_OFFICER_QUOTA, minimum PER_OFFICER_QUOTA
# raises:  nothing (fallback on DB failure)
async def _compute_cap(unit_id: int) -> int:
    """Query MySQL database to compute the dynamic capacity based on active officers."""
    from db.connection import execute_query
    from db.lookup_cache import get_descendant_units_mem

    try:
        descendant_ids = get_descendant_units_mem(unit_id)
        if descendant_ids:
            placeholders = ",".join(["%s"] * len(descendant_ids))
            rows = await execute_query(
                f"SELECT COUNT(*) AS n FROM Employee WHERE UnitID IN ({placeholders}) AND is_active = TRUE",
                tuple(descendant_ids),
            )
            headcount = int(rows[0]["n"]) if rows else 0
        else:
            headcount = 0
    except Exception as e:
        print(f"WARNING: dynamic cap headcount lookup failed for unit {unit_id} descendants: {e}", file=sys.stderr)
        headcount = 0

    if headcount == 0:
        try:
            rows = await execute_query(
                "SELECT COUNT(*) AS n FROM Employee WHERE UnitID = %s AND is_active = TRUE",
                (unit_id,),
            )
            headcount = int(rows[0]["n"]) if rows else 0
        except Exception as e:
            print(f"WARNING: fallback headcount lookup failed for unit {unit_id}: {e}", file=sys.stderr)
            headcount = 1

    headcount = max(headcount, 1)
    return headcount * PER_OFFICER_QUOTA


# CONTRACT
# takes:  unit_id (int)
# returns: (int) — the computed or cached station capacity
# raises:  nothing
async def _get_or_compute_cap(unit_id: int) -> int:
    """
    Get the station's capacity limit.
    Checks local memory first (1h TTL), then Catalyst Cache (24h TTL), falling back to MySQL.
    """
    now = time.monotonic()

    # 1. Local memory check
    if unit_id in _local_caps:
        cap, expiry = _local_caps[unit_id]
        if now < expiry:
            return cap

    # 2. Catalyst Cache check
    cap_cache_key = f"rate_limit_station_{unit_id}_cap"
    try:
        cached_cap = await get_value(cap_cache_key)
        if cached_cap is not None:
            cap = int(cached_cap)
            _local_caps[unit_id] = (cap, now + _CAP_TTL_SECONDS)
            return cap
    except Exception as e:
        print(f"WARNING: Failed to retrieve cached cap for unit {unit_id}: {e}", file=sys.stderr)

    # 3. MySQL fallback computation
    cap = await _compute_cap(unit_id)

    # Cache back to local memory and Catalyst Cache
    _local_caps[unit_id] = (cap, now + _CAP_TTL_SECONDS)
    try:
        await put_value(cap_cache_key, str(cap), expiry_in_hours=24)
    except Exception as e:
        print(f"WARNING: Failed to write cap to Cache for unit {unit_id}: {e}", file=sys.stderr)

    return cap


# CONTRACT
# takes:  unit_id (int | None) — the officer's station id from the JWT
# returns: (RateLimitResult) — allow/deny plus counters for the response
# raises:  nothing (failures log warning and fail-open)
async def check_and_increment(unit_id: int | None) -> RateLimitResult:
    """
    The hot path. Called by request middleware.
    Reads and updates the station's JSON counter slot inside Catalyst Cache.
    """
    now = time.time()

    if os.getenv("DISABLE_RATE_LIMIT") == "true":
        return RateLimitResult(True, unit_id or -1, 999999, 0, now)

    if unit_id is None:
        return RateLimitResult(True, -1, None, 0, now)

    try:
        # 1. Resolve capacity
        cap = await _get_or_compute_cap(unit_id)

        # 2. Retrieve slot payload from Catalyst Cache
        key = _cache_key(unit_id)
        val = await get_value(key)
        
        data = None
        if val is not None:
            try:
                data = json.loads(val)
            except Exception:
                pass

        # 3. Process rolling timer logic
        if data is None or not isinstance(data, dict):
            # First request ever, or cache key got evicted: start timer and set count to 1
            count = 1
            window_start = now
        else:
            count = data.get("count", 0)
            window_start = data.get("window_start", now)

            # Check if current window has rolled over (6 hours elapsed since window_start)
            if now - window_start >= WINDOW_SECONDS:
                count = 1
                window_start = now
            else:
                # Still within the active 6-hour window: check if cap is reached
                if count >= cap:
                    return RateLimitResult(False, unit_id, cap, count, window_start)
                count += 1

        # 4. Save updated slot back to Cache
        updated_data = {
            "unit_id": unit_id,
            "count": count,
            "window_start": window_start
        }
        # Keep the cache slot alive for 24 hours to prevent eviction of active station limits
        await put_value(key, json.dumps(updated_data), expiry_in_hours=24)

        return RateLimitResult(True, unit_id, cap, count, window_start)

    except Exception as e:
        # FAIL-OPEN on cache/deserialization failure
        print(f"[FAIL-OPEN] Rate Limiter failure for unit {unit_id}: {e}", file=sys.stderr)
        return RateLimitResult(True, unit_id, None, 0, now)


# ── Lifecycle Stubs ──────────────────────────────────────────────────────────
# Retained for compatibility with the FastAPI server lifespan imports.
def start_rate_limiter() -> None:
    """No-op. Pure cache rate limiter requires no background sync thread."""
    pass


async def stop_rate_limiter() -> None:
    """No-op. Pure cache rate limiter requires no background cleanup."""
    pass


def _reset_for_tests() -> None:
    """Clear local memory caches for unit testing isolation."""
    _local_caps.clear()
